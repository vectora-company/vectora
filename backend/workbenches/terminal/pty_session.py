"""PtySession — pseudo-terminal cross-platform.

Abstrai ``pywinpty`` (Windows/ConPTY) e ``ptyprocess`` (macOS/Linux) atrás de
uma única classe assíncrona. I/O externo em **bytes** (o que o WebSocket envia
e recebe); a conversão para str (Windows) é feita dentro da classe.

A leitura roda num executor (a API dos backends é síncrona/bloqueante) e
empurra para uma ``asyncio.Queue`` consumida pelo handler WS.
"""

from __future__ import annotations

import asyncio
import contextlib
import errno
import logging
import os
import platform
import shutil
import signal
import struct
import sys
import threading
import time
from collections import deque
from pathlib import Path
from typing import (
    TYPE_CHECKING,
)

if TYPE_CHECKING:
    from backend.sandbox.policy import SandboxPolicy
    from backend.workbenches.terminal.types.terminal import (
        PtyBackend,
        PtyProcess,
        ScrollbackWindow,
        TerminalInputResult,
    )

logger = logging.getLogger(__name__)

_IS_WINDOWS = platform.system() == "Windows"


def _load_pty_backend() -> PtyBackend | None:
    """Carrega o backend de PTY da plataforma: pywinpty no Windows, ptyprocess fora.

    Import dinâmico via importlib: as libs são mutuamente exclusivas por SO e não
    resolvem estaticamente na outra plataforma — resolver dinamicamente evita o
    type checker falhar em ``winpty`` no Linux (e vice-versa). Retorna None se o
    backend não estiver instalado; o caller degrada com erro tratado.
    """
    import importlib

    module = "winpty" if _IS_WINDOWS else "ptyprocess"
    try:
        return importlib.import_module(module).PtyProcess
    except Exception:  # pragma: no cover — backend de PTY indisponível na plataforma
        return None


_Backend = _load_pty_backend()


class _PosixSpawnPtyProcess:
    """PTY Linux iniciado com posix_spawn, sem fork do processo backend."""

    def __init__(self, pid: int, master_fd: int) -> None:
        self.pid = pid
        self.fd = master_fd
        self._wait_lock = threading.Lock()
        self._status: int | None = None
        self._closed = False

    @classmethod
    def spawn(
        cls,
        argv: list[str],
        *,
        cwd: str,
        env: dict[str, str],
        rows: int,
        cols: int,
    ) -> _PosixSpawnPtyProcess:
        import fcntl
        import pty
        import termios

        setsid = shutil.which("setsid")
        if setsid is None or not hasattr(os, "posix_spawn"):
            raise NotImplementedError("posix_spawn com setsid não está disponível")
        master_fd, slave_fd = pty.openpty()
        try:
            slave_name = os.ttyname(slave_fd)
            fcntl.ioctl(
                master_fd,
                termios.TIOCSWINSZ,
                struct.pack("HHHH", rows, cols, 0, 0),
            )
            os.close(slave_fd)
            slave_fd = -1
            shell = "/bin/sh"
            command = [
                setsid,
                "-c",
                "--",
                shell,
                "-c",
                'cd "$1" || exit; shift; exec "$@"',
                "vectora-pty",
                cwd,
                *argv,
            ]
            actions = [
                (os.POSIX_SPAWN_OPEN, 0, slave_name, os.O_RDWR, 0),
                (os.POSIX_SPAWN_DUP2, 0, 1),
                (os.POSIX_SPAWN_DUP2, 0, 2),
            ]
            pid = os.posix_spawn(
                setsid,
                command,
                env,
                file_actions=actions,
                setpgroup=os.getpgrp(),
            )
            for _ in range(1000):
                try:
                    if os.getsid(pid) == pid:
                        break
                except ProcessLookupError:
                    # Um comando curto pode terminar antes de completar o
                    # handshake. O PTY continua disponível para ler a saída.
                    break
                time.sleep(0.001)
            else:
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, signal.SIGKILL)
                with contextlib.suppress(ChildProcessError):
                    os.waitpid(pid, 0)
                raise RuntimeError("setsid não estabeleceu a sessão do terminal")
            return cls(pid, master_fd)
        except Exception:
            if slave_fd >= 0:
                with contextlib.suppress(OSError):
                    os.close(slave_fd)
            os.close(master_fd)
            raise

    def read(self, size: int) -> bytes:
        try:
            return os.read(self.fd, size)
        except OSError as exc:
            if exc.errno == errno.EIO:
                raise EOFError("PTY fechado") from exc
            raise

    def write(self, data: bytes | str) -> int:
        payload = data.encode("utf-8") if isinstance(data, str) else data
        return os.write(self.fd, payload)

    def setwinsize(self, rows: int, cols: int) -> None:
        import fcntl
        import termios

        fcntl.ioctl(
            self.fd,
            termios.TIOCSWINSZ,
            struct.pack("HHHH", rows, cols, 0, 0),
        )

    def isalive(self) -> bool:
        with self._wait_lock:
            if self._status is not None:
                return False
            try:
                pid, status = os.waitpid(self.pid, os.WNOHANG)
            except ChildProcessError:
                self._status = 0
                return False
            if pid == 0:
                return True
            self._status = status
            return False

    def terminate(self, force: bool = False) -> bool:
        with self._wait_lock:
            if self._status is None:
                try:
                    child_pid, status = os.waitpid(self.pid, os.WNOHANG)
                except ChildProcessError:
                    self._status = 0
                    child_pid = self.pid
                    status = 0
                if child_pid == 0:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(self.pid, signal.SIGHUP)
                    if force:
                        with contextlib.suppress(ProcessLookupError):
                            os.killpg(self.pid, signal.SIGKILL)
                        try:
                            _, status = os.waitpid(self.pid, 0)
                        except ChildProcessError:
                            status = 0
                        self._status = status
                else:
                    self._status = status
        self.close()
        return True

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        with contextlib.suppress(OSError):
            os.close(self.fd)


def _default_shell() -> list[str]:
    """Comando do shell padrão da plataforma."""
    if _IS_WINDOWS:
        # Prefere pwsh (PowerShell 7) se disponível; senão cmd.exe.
        from shutil import which

        if which("pwsh.exe"):
            return ["pwsh.exe", "-NoLogo"]
        return ["cmd.exe"]
    configured = os.environ.get("SHELL", "").strip()
    shell = shutil.which(configured) if configured else None
    if shell:
        return [shell]
    return [shutil.which("bash") or shutil.which("sh") or "/bin/sh"]


def _terminal_environment(
    inherited_env: dict[str, str],
    overrides: dict[str, str],
    *,
    project_root: Path,
    python_prefix: str,
) -> dict[str, str]:
    """Remove do shell só o venv usado para iniciar a Vectora em desenvolvimento."""
    base_env = inherited_env.copy()
    configured_venv = base_env.get("VIRTUAL_ENV")
    if configured_venv:
        try:
            venv_root = Path(configured_venv).expanduser().resolve()
            runtime_prefix = Path(python_prefix).expanduser().resolve()
            venv_root.relative_to(project_root.resolve())
            is_vectora_venv = venv_root == runtime_prefix
        except (OSError, ValueError):
            is_vectora_venv = False

        if is_vectora_venv:
            base_env.pop("VIRTUAL_ENV", None)
            path_entries = base_env.get("PATH", "").split(os.pathsep)
            filtered_entries: list[str] = []
            for entry in path_entries:
                if not entry:
                    filtered_entries.append(entry)
                    continue
                try:
                    Path(entry).expanduser().resolve().relative_to(venv_root)
                except (OSError, ValueError):
                    filtered_entries.append(entry)
            if "PATH" in base_env:
                base_env["PATH"] = os.pathsep.join(filtered_entries)

    return {**base_env, **overrides}


class PtySession:
    """Sessão de pseudo-terminal — wrapper async cross-platform.

    Use ``create_async()`` em fluxos assíncronos (ou ``create()`` em integrações
    síncronas legadas) para iniciar o processo e o read-loop. ``read()``
    devolve bytes ou ``None`` quando o processo encerra.
    """

    #: Tamanho máximo do scrollback retido por sessão — limita memória por PTY
    #: de longa duração sem truncar o replay em reconexões normais.
    SCROLLBACK_MAX_BYTES = 64 * 1024

    def __init__(
        self,
        terminal_id: str,
        workspace_id: str,
        thread_id: str,
        proc: PtyProcess,
        user_id: str = "local",
    ) -> None:
        self.terminal_id = terminal_id
        self.workspace_id = workspace_id
        self.thread_id = thread_id
        self.user_id = user_id
        self._proc = proc
        # Fan-out: cada WS que abre este terminal ganha sua própria fila via
        # subscribe() — o read-loop faz broadcast do mesmo chunk pra todas as
        # filas registradas, garantindo que múltiplas abas no mesmo
        # terminal_id recebam a saída de forma independente.
        self._subscribers: list[asyncio.Queue[bytes | None]] = []
        # Buffer circular do output já emitido — permite que um WS que
        # reconecta (reload de página, troca de aba) receba o scroll-back
        # acumulado antes de passar a receber broadcast ao vivo.
        self._scrollback = bytearray()
        self._scrollback_start = 0
        self._next_cursor = 0
        self._input_ids: deque[str] = deque(maxlen=128)
        self._input_lock = threading.Lock()
        self._rate_lock = threading.Lock()
        self._rate_events: deque[float] = deque()
        self._closed = False
        self._read_task: asyncio.Task[None] | None = None
        self._spawned_at = time.perf_counter()
        self._first_output_logged = False

    # ── Factory ──────────────────────────────────────────────────────────────

    @classmethod
    def create(
        cls,
        *,
        terminal_id: str,
        workspace_id: str,
        thread_id: str,
        cwd: str,
        user_id: str = "local",
        env: dict[str, str] | None = None,
        cols: int = 80,
        rows: int = 24,
        argv: list[str] | None = None,
        policy: SandboxPolicy | None = None,
        egress_dir: str | None = None,
    ) -> PtySession:
        if _Backend is None:
            raise RuntimeError(
                "Backend de PTY indisponível (instale pywinpty no Windows ou "
                "ptyprocess no Unix)."
            )

        proc, cmd = cls._spawn_process(
            cwd=cwd,
            env=env,
            argv=argv,
            cols=cols,
            rows=rows,
            policy=policy,
            egress_dir=egress_dir,
        )

        session = cls(
            terminal_id=terminal_id,
            workspace_id=workspace_id,
            thread_id=thread_id,
            user_id=user_id,
            proc=proc,
        )
        session._read_task = asyncio.create_task(
            session._read_loop(), name=f"pty-read-{terminal_id}"
        )
        logger.info(
            "pty_session: spawn %s (terminal=%s workspace=%s)",
            cmd[0],
            terminal_id,
            workspace_id,
        )
        return session

    @classmethod
    async def create_async(
        cls,
        *,
        terminal_id: str,
        workspace_id: str,
        thread_id: str,
        cwd: str,
        user_id: str = "local",
        env: dict[str, str] | None = None,
        cols: int = 80,
        rows: int = 24,
        argv: list[str] | None = None,
        policy: SandboxPolicy | None = None,
        egress_dir: str | None = None,
    ) -> PtySession:
        """Inicia o PTY fora do event loop e registra o read-loop neste loop."""
        spawn_task = asyncio.get_running_loop().create_task(
            asyncio.to_thread(
                cls._spawn_process,
                cwd=cwd,
                env=env,
                argv=argv,
                cols=cols,
                rows=rows,
                policy=policy,
                egress_dir=egress_dir,
                fast_spawn=True,
            ),
            name=f"pty-spawn-{terminal_id}",
        )
        try:
            proc, cmd = await asyncio.shield(spawn_task)
        except asyncio.CancelledError:

            def terminate_orphaned_process(
                completed: asyncio.Task[tuple[PtyProcess, list[str]]],
            ) -> None:
                if completed.cancelled():
                    return
                try:
                    spawned_proc, _ = completed.result()
                except Exception:
                    return
                try:
                    spawned_proc.terminate(force=True)
                except Exception:
                    logger.exception(
                        "pty_session.cancelled_spawn_terminate_failed terminal=%s",
                        terminal_id,
                    )
                close_process = getattr(spawned_proc, "close", None)
                if callable(close_process):
                    with contextlib.suppress(Exception):
                        close_process()
                logger.info(
                    "pty_session.cancelled_spawn_cleaned terminal=%s", terminal_id
                )

            spawn_task.add_done_callback(terminate_orphaned_process)
            raise
        session = cls(
            terminal_id=terminal_id,
            workspace_id=workspace_id,
            thread_id=thread_id,
            user_id=user_id,
            proc=proc,
        )
        session._read_task = asyncio.create_task(
            session._read_loop(), name=f"pty-read-{terminal_id}"
        )
        logger.info(
            "pty_session: spawn %s (terminal=%s workspace=%s)",
            cmd[0],
            terminal_id,
            workspace_id,
        )
        return session

    @staticmethod
    def _spawn_process(
        *,
        cwd: str,
        env: dict[str, str] | None,
        argv: list[str] | None,
        cols: int = 80,
        rows: int = 24,
        policy: SandboxPolicy | None,
        egress_dir: str | None,
        fast_spawn: bool = False,
    ) -> tuple[PtyProcess, list[str]]:
        """Constrói e inicia o processo; seguro para execução em thread."""
        if _Backend is None and not (
            fast_spawn and platform.system() == "Linux" and shutil.which("setsid")
        ):
            raise RuntimeError(
                "Backend de PTY indisponível (instale pywinpty no Windows ou "
                "ptyprocess no Unix)."
            )

        prepare_started = time.perf_counter()
        cmd = argv or _default_shell()
        merged_env = _terminal_environment(
            dict(os.environ),
            env or {},
            project_root=Path(__file__).resolve().parents[2],
            python_prefix=sys.prefix,
        )

        # PTY interativo compartilha a MESMA política jailada
        # (backend.sandbox.workspace_jail) que `terminal`/`file_write`
        # daquela workspace: mesmos namespaces/rw_paths/ro_paths do bwrap.
        # Só `backend="local"` suporta PTY interativo sandboxado (docker/
        # ssh/modal exigiriam `-it`/`-tt`) — e só existe em Linux (bwrap).
        # Nunca cai silenciosamente pra shell sem proteção quando o usuário
        # configurou `[sandbox]`.
        if policy is not None and policy.enabled:
            if policy.backend != "local":
                raise RuntimeError(
                    f"Terminal interativo sandboxado ainda não suporta "
                    f"backend={policy.backend!r} — use a tool `terminal` "
                    "(comandos one-shot) ou desative [sandbox] pra essa "
                    "workspace."
                )
            from shutil import which

            if which("bwrap") is None:
                raise RuntimeError(
                    "bwrap não está disponível nesta plataforma — sandbox "
                    "indisponível para terminal interativo."
                )
            from backend.sandbox.dry_run import build_bwrap_command

            # Endurecido por dentro (rlimits, no_new_privs, Landlock) e, por
            # fora, com o filtro seccomp: o mesmo conjunto do worker.
            cmd = [
                sys.executable,
                "-m",
                "backend.sandbox.jail_exec",
                *(["--require-seccomp"] if policy.require_full_isolation else []),
                "--",
                *build_bwrap_command(
                    policy, cwd, cmd, egress_dir=egress_dir, harden=True
                ),
            ]

        # pywinpty aceita lista ou string; ptyprocess espera argv (lista).
        prepare_ms = (time.perf_counter() - prepare_started) * 1000
        spawn_started = time.perf_counter()
        try:
            if fast_spawn and platform.system() == "Linux" and shutil.which("setsid"):
                proc = _PosixSpawnPtyProcess.spawn(
                    cmd,
                    cwd=cwd,
                    env=merged_env,
                    rows=rows,
                    cols=cols,
                )
            else:
                backend = _Backend
                if backend is None:
                    raise RuntimeError("Backend de PTY não disponível")
                proc = backend.spawn(
                    cmd,
                    dimensions=(rows, cols),
                    cwd=cwd,
                    env=merged_env,
                )
        except Exception as exc:
            logger.exception(
                "pty_session.spawn_failed command=%s prepare_ms=%.1f spawn_ms=%.1f",
                Path(cmd[0]).name,
                prepare_ms,
                (time.perf_counter() - spawn_started) * 1000,
            )
            raise RuntimeError(f"Falha ao iniciar shell: {exc}") from exc
        spawn_ms = (time.perf_counter() - spawn_started) * 1000
        log = logger.warning if spawn_ms >= 1000 else logger.info
        log(
            "pty_session.spawn_complete command=%s sandboxed=%s prepare_ms=%.1f spawn_ms=%.1f",
            Path(cmd[0]).name,
            bool(policy is not None and policy.enabled),
            prepare_ms,
            spawn_ms,
        )
        return proc, cmd

    # ── Read / Write / Resize / Close ────────────────────────────────────────

    async def _read_loop(self) -> None:
        loop = asyncio.get_event_loop()
        try:
            while not self._closed:
                try:
                    data = await loop.run_in_executor(
                        None, lambda: self._proc.read(4096)
                    )
                except EOFError:
                    break
                except Exception:
                    if self._closed:
                        return
                    logger.debug("pty_session: erro no read-loop %s", self.terminal_id)
                    break

                if not data:
                    break
                if not self._first_output_logged:
                    self._first_output_logged = True
                    logger.info(
                        "pty_session.first_output terminal=%s delay_ms=%.1f",
                        self.terminal_id,
                        (time.perf_counter() - self._spawned_at) * 1000,
                    )
                if isinstance(data, str):
                    data = data.encode("utf-8", errors="replace")
                try:
                    await self._broadcast(data)
                except asyncio.CancelledError:
                    return
        finally:
            await self._broadcast(None)

    async def _broadcast(self, data: bytes | None) -> None:
        if data is not None:
            self._scrollback.extend(data)
            self._next_cursor += len(data)
            overflow = len(self._scrollback) - self.SCROLLBACK_MAX_BYTES
            if overflow > 0:
                del self._scrollback[:overflow]
                self._scrollback_start = self._next_cursor - len(self._scrollback)
        for q in self._subscribers:
            with contextlib.suppress(asyncio.QueueFull):
                q.put_nowait(data)

    def subscribe(self) -> asyncio.Queue[bytes | None]:
        """Registra um novo consumidor — cada WS conectado a este terminal
        chama isso pra ganhar sua própria fila (broadcast, não round-robin).

        Se já há scroll-back acumulado (reconexão a uma sessão que já
        produziu output), o snapshot atual do buffer entra como primeiro
        item da fila — o consumidor lê o histórico antes de qualquer chunk
        ao vivo. A captura e o registro acontecem sem `await` entre eles,
        então nenhum broadcast concorrente pode intercalar duplicando ou
        pulando bytes.
        """
        q: asyncio.Queue[bytes | None] = asyncio.Queue(maxsize=4096)
        if self._scrollback:
            q.put_nowait(bytes(self._scrollback))
        self._subscribers.append(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[bytes | None]) -> None:
        with contextlib.suppress(ValueError):
            self._subscribers.remove(q)

    def read_since(self, cursor: int | None, max_bytes: int = 8192) -> ScrollbackWindow:
        """Lê uma janela não consumidora do scrollback usando cursor absoluto.

        O cursor é a quantidade total de bytes emitidos pela sessão. Como o
        scrollback é limitado, um cursor antigo pode ficar fora da janela;
        nesse caso ``truncated`` informa ao consumidor que houve perda do
        prefixo, sem alterar o fluxo de broadcast para os WebSockets.
        """
        limit = int(max_bytes)
        if limit < 1:
            raise ValueError("max_bytes deve ser positivo")
        limit = min(limit, self.SCROLLBACK_MAX_BYTES)
        requested = self._scrollback_start if cursor is None else int(cursor)
        if requested < 0 or requested > self._next_cursor:
            raise ValueError("cursor inválido")
        truncated = requested < self._scrollback_start
        start = max(requested, self._scrollback_start)
        offset = start - self._scrollback_start
        chunk = bytes(self._scrollback[offset : offset + limit])
        next_cursor = start + len(chunk)
        return {
            "data": chunk,
            "cursor": next_cursor,
            "alive": self.is_alive() and not self._closed,
            "truncated": truncated,
            "has_more": next_cursor < self._next_cursor,
        }

    def consume_rate_limit(
        self, *, limit: int = 60, window_s: float = 10.0
    ) -> float | None:
        """Registra uma operação e informa os segundos restantes quando excedida."""
        now = time.monotonic()
        with self._rate_lock:
            while self._rate_events and now - self._rate_events[0] >= window_s:
                self._rate_events.popleft()
            if len(self._rate_events) >= limit:
                return max(0.1, window_s - (now - self._rate_events[0]))
            self._rate_events.append(now)
        return None

    def write(self, data: bytes) -> bool:
        if self._closed:
            return False
        try:
            if _IS_WINDOWS:
                # pywinpty espera str
                self._proc.write(data.decode("utf-8", errors="replace"))
            else:
                self._proc.write(data)
            return True
        except Exception:
            logger.debug("pty_session: write falhou %s", self.terminal_id)
            return False

    def write_input(self, data: bytes, request_id: str) -> TerminalInputResult:
        """Escreve uma entrada idempotente e devolve estado observável."""
        if not request_id:
            return {"status": "error", "code": "request_id_required"}
        with self._input_lock:
            if request_id in self._input_ids:
                return {"status": "duplicate", "terminal_id": self.terminal_id}
            if not self.is_alive() or self._closed:
                return {
                    "status": "error",
                    "code": "closed",
                    "terminal_id": self.terminal_id,
                }
            if not self.write(data):
                return {
                    "status": "error",
                    "code": "write_failed",
                    "terminal_id": self.terminal_id,
                }
            self._input_ids.append(request_id)
            return {"status": "accepted", "terminal_id": self.terminal_id}

    def resize(self, cols: int, rows: int) -> None:
        try:
            self._proc.setwinsize(rows, cols)
        except Exception:
            logger.debug("pty_session: resize falhou %s", self.terminal_id)

    def is_alive(self) -> bool:
        try:
            return bool(self._proc.isalive())
        except Exception:
            return False

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self._proc.terminate(force=True)
        except Exception:
            logger.debug("pty_session: terminate falhou %s", self.terminal_id)
        close_process = getattr(self._proc, "close", None)
        if callable(close_process):
            with contextlib.suppress(Exception):
                close_process()
        if self._read_task and not self._read_task.done():
            self._read_task.cancel()
        logger.info("pty_session: encerrado %s", self.terminal_id)
