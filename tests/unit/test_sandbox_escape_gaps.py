"""Brechas do jail fechadas depois da comparação com o ai-jail, no jail real."""

from __future__ import annotations

import platform
import subprocess
from pathlib import Path

import pytest

from backend.sandbox import workspace_jail
from backend.sandbox.dry_run import build_bwrap_command, preview_bwrap_command
from backend.sandbox.landlock import landlock_abi_version
from backend.sandbox.linux import run_local_sandboxed
from backend.sandbox.policy import SandboxPolicy
from tests.json_values import as_str
from tests.unit.test_sandbox_escape import _KILLED_BY_SIGSYS, _no_jail, _py
from tests.unit.test_sandbox_hardening import _bwrap_works

real_bwrap = pytest.mark.skipif(
    not _bwrap_works(), reason="bwrap sem user namespaces neste ambiente"
)
only_x86_64 = pytest.mark.skipif(
    platform.machine() != "x86_64", reason="números de syscall de x86_64"
)


def _errno_of(call: str) -> str:
    return _py(
        "import ctypes\n"
        "libc = ctypes.CDLL(None, use_errno=True)\n"
        f"rc = {call}\n"
        "print(rc, ctypes.get_errno())\n"
    )


@real_bwrap
@only_x86_64
@pytest.mark.asyncio
async def test_clone3_responde_enosys_e_nao_cria_namespace(tmp_path: Path) -> None:
    """``clone3`` leva as flags numa estrutura que o seccomp não inspeciona;
    ``ENOSYS`` faz a glibc recair em ``clone``, que o filtro examina."""
    pytest.importorskip("pyseccomp")
    chamada = (
        "libc.syscall(435, ctypes.byref((ctypes.c_uint64 * 11)"
        "(0x10000000, 0, 0, 0, 17)), 88)"
    )

    (resultado,) = await _no_jail(tmp_path, _errno_of(chamada))

    assert as_str(resultado["stdout"]).split() == ["-1", "38"]


@real_bwrap
@only_x86_64
@pytest.mark.asyncio
async def test_tiocsti_com_bits_altos_tambem_e_negado(tmp_path: Path) -> None:
    """O kernel lê o pedido do ``ioctl`` em 32 bits; o filtro precisa também."""
    pytest.importorskip("pyseccomp")
    chamada = "libc.syscall(16, 0, ctypes.c_uint64(0x100005412), b'x')"

    (resultado,) = await _no_jail(tmp_path, _errno_of(chamada))

    assert as_str(resultado["stdout"]).split() == ["-1", "1"]


@real_bwrap
@only_x86_64
@pytest.mark.parametrize(
    ("nome", "numero"),
    [("open_tree", 428), ("fsopen", 430), ("pidfd_getfd", 438), ("kcmp", 312)],
)
@pytest.mark.asyncio
async def test_api_nova_de_montagem_e_introspeccao_sao_negadas(
    tmp_path: Path, nome: str, numero: int
) -> None:
    pytest.importorskip("pyseccomp")

    (resultado,) = await _no_jail(
        tmp_path, _py(f"import ctypes; ctypes.CDLL(None).syscall({numero}, 0, 0, 0)")
    )

    assert resultado["exit_code"] in _KILLED_BY_SIGSYS, (nome, resultado)


@real_bwrap
@pytest.mark.parametrize("familia", [15, 17, 31, 38, 40])
@pytest.mark.asyncio
async def test_familias_de_socket_perigosas_sao_negadas(
    tmp_path: Path, familia: int
) -> None:
    pytest.importorskip("pyseccomp")
    codigo = (
        "import socket\n"
        f"try: socket.socket({familia}, socket.SOCK_SEQPACKET, 0); print('aberto')\n"
        "except OSError as erro: print(erro.errno)\n"
    )

    (resultado,) = await _no_jail(tmp_path, _py(codigo))

    assert as_str(resultado["stdout"]).strip() == "1"


@real_bwrap
@pytest.mark.asyncio
async def test_sockets_comuns_e_netlink_continuam_funcionando(tmp_path: Path) -> None:
    codigo = (
        "import socket\n"
        "socket.socket(socket.AF_INET, socket.SOCK_STREAM).close()\n"
        "socket.socketpair()[0].close()\n"
        "print(len(socket.if_nameindex()) > 0)\n"
    )

    (resultado,) = await _no_jail(tmp_path, _py(codigo))

    assert as_str(resultado["stdout"]).strip() == "True"


@real_bwrap
@pytest.mark.skipif(landlock_abi_version() < 2, reason="Landlock sem REFER")
@pytest.mark.asyncio
async def test_mover_arquivo_entre_pastas_do_workspace_funciona(tmp_path: Path) -> None:
    (resultado,) = await _no_jail(
        tmp_path,
        _py(
            "import os\n"
            "os.mkdir('a'); os.mkdir('b'); open('a/x', 'w').close()\n"
            "os.rename('a/x', 'b/x'); print('ok')\n"
        ),
    )

    assert as_str(resultado["stdout"]).strip() == "ok", resultado


@real_bwrap
@pytest.mark.skipif(landlock_abi_version() < 6, reason="Landlock sem escopo")
@pytest.mark.asyncio
async def test_socket_abstrato_do_host_fica_fora_do_alcance(tmp_path: Path) -> None:
    import socket

    nome = f"\0vectora-teste-{tmp_path.name}"
    with socket.socket(socket.AF_UNIX) as servidor:
        servidor.bind(nome)
        servidor.listen()
        codigo = (
            "import socket\n"
            "try:\n"
            f"    socket.socket(socket.AF_UNIX).connect({nome!r}); print('conectou')\n"
            "except OSError as erro: print(erro.errno)\n"
        )
        (resultado,) = await _no_jail(
            tmp_path, _py(codigo), policy=SandboxPolicy(enabled=True, network="open")
        )

    assert as_str(resultado["stdout"]).strip() == "1"


def _git(*args: str) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(  # noqa: S603
        ["git", *args],  # noqa: S607
        capture_output=True,
        check=False,
    )


def _repo(path: Path) -> None:
    assert _git("init", "-q", str(path)).returncode == 0


@real_bwrap
@pytest.mark.asyncio
async def test_git_nao_pode_ser_renomeado_para_trocar_os_hooks(tmp_path: Path) -> None:
    _repo(tmp_path)

    (resultado,) = await _no_jail(tmp_path, "mv .git .git-antigo")

    assert resultado["exit_code"] != 0
    assert (tmp_path / ".git" / "config").is_file()


@real_bwrap
@pytest.mark.asyncio
async def test_hooks_ausentes_nao_podem_ser_criados(tmp_path: Path) -> None:
    import shutil

    _repo(tmp_path)
    shutil.rmtree(tmp_path / ".git" / "hooks")

    (resultado,) = await _no_jail(
        tmp_path, "mkdir -p .git/hooks && echo x > .git/hooks/pre-commit"
    )

    assert resultado["exit_code"] != 0
    assert not (tmp_path / ".git" / "hooks" / "pre-commit").exists()


@real_bwrap
@pytest.mark.asyncio
async def test_arquivo_git_de_worktree_e_somente_leitura(tmp_path: Path) -> None:
    (tmp_path / ".git").write_text("gitdir: /outro/lugar\n", encoding="utf-8")

    (resultado,) = await _no_jail(tmp_path, "echo 'gitdir: ./falso' > .git")

    assert resultado["exit_code"] != 0
    assert "falso" not in (tmp_path / ".git").read_text(encoding="utf-8")


@real_bwrap
@pytest.mark.asyncio
async def test_commit_continua_funcionando_com_git_protegido(tmp_path: Path) -> None:
    _repo(tmp_path)

    (resultado,) = await _no_jail(
        tmp_path,
        "echo a > a && git add a && git -c user.name=t -c user.email=t@t commit -qm a",
    )

    assert resultado["exit_code"] == 0, resultado


@real_bwrap
@only_x86_64
@pytest.mark.asyncio
async def test_execucao_avulsa_aplica_seccomp_e_endurecimento(tmp_path: Path) -> None:
    pytest.importorskip("pyseccomp")
    policy = SandboxPolicy(enabled=True)

    negada = await run_local_sandboxed(
        ["sh", "-c", "unshare -U true"], str(tmp_path), policy, timeout_s=20.0
    )
    estado = await run_local_sandboxed(
        ["grep", "-E", "^(NoNewPrivs|Seccomp):", "/proc/self/status"],
        str(tmp_path),
        policy,
        timeout_s=20.0,
    )

    assert negada.exit_code != 0
    assert estado.stdout.split() == ["NoNewPrivs:", "1", "Seccomp:", "2"]


@pytest.mark.asyncio
async def test_isolamento_exigido_e_recusado_no_wsl2_sem_seccomp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(workspace_jail, "_is_windows", lambda: True)

    async def argv(
        self: workspace_jail.WorkspaceJailManager,
        workspace_dir: str,
        policy: SandboxPolicy,
    ) -> list[str]:
        return ["nao-deve-ser-executado"]

    monkeypatch.setattr(workspace_jail.WorkspaceJailManager, "_build_wsl2_argv", argv)
    manager = workspace_jail.WorkspaceJailManager()

    with pytest.raises(workspace_jail.WorkerSpawnError, match="seccomp"):
        await manager.get_or_spawn(
            "ws",
            str(tmp_path),
            SandboxPolicy(enabled=True, require_full_isolation=True),
        )


@real_bwrap
@pytest.mark.asyncio
async def test_commondir_nao_desvia_a_configuracao_do_git(tmp_path: Path) -> None:
    """``.git/commondir`` faz o ``git`` ler configuração e hooks de outra pasta."""
    _repo(tmp_path)

    (resultado,) = await _no_jail(tmp_path, "echo /tmp/falso > .git/commondir")
    status = _git("-C", str(tmp_path), "status", "--short")

    assert resultado["exit_code"] != 0
    assert status.returncode == 0, status.stderr


@real_bwrap
@pytest.mark.parametrize(
    "git_dir", ["libs/interno/.git", ".git/modules/sub"], ids=["aninhado", "modulo"]
)
@pytest.mark.asyncio
async def test_repositorios_internos_tambem_sao_protegidos(
    tmp_path: Path, git_dir: str
) -> None:
    _repo(tmp_path)
    interno = tmp_path / git_dir
    interno.parent.mkdir(parents=True, exist_ok=True)
    assert _git("init", "-q", "--bare", str(interno)).returncode == 0

    hook, config = await _no_jail(
        tmp_path,
        f"echo x > {git_dir}/hooks/pre-commit",
        f"echo '[core]' >> {git_dir}/config",
    )

    assert hook["exit_code"] != 0
    assert config["exit_code"] != 0


@real_bwrap
@pytest.mark.asyncio
async def test_workspace_que_contem_o_home_nao_expoe_credenciais(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for nome in (".ssh", ".aws", ".gnupg"):
        (tmp_path / nome).mkdir()
        (tmp_path / nome / "segredo").write_text("segredo-do-host", encoding="utf-8")
    monkeypatch.setenv("HOME", str(tmp_path))

    (resultado,) = await _no_jail(
        tmp_path, "cat .ssh/segredo .aws/segredo .gnupg/segredo"
    )

    assert "segredo-do-host" not in as_str(resultado["stdout"])


@real_bwrap
@pytest.mark.asyncio
async def test_jail_nao_tem_capacidades_nem_segredos_de_etc(tmp_path: Path) -> None:
    argv = build_bwrap_command(SandboxPolicy(enabled=True), str(tmp_path), ["true"])

    (resultado,) = await _no_jail(tmp_path, "cat /etc/shadow | wc -c")

    assert argv[argv.index("--cap-drop") + 1] == "ALL"
    assert as_str(resultado["stdout"]).strip() == "0"


@real_bwrap
@only_x86_64
@pytest.mark.asyncio
async def test_tioclinux_e_negado(tmp_path: Path) -> None:
    pytest.importorskip("pyseccomp")

    (resultado,) = await _no_jail(
        tmp_path, _errno_of("libc.syscall(16, 0, 0x541C, b'x')")
    )

    assert as_str(resultado["stdout"]).split() == ["-1", "1"]


def test_previa_do_comando_nao_altera_o_repositorio(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()

    preview_bwrap_command(SandboxPolicy(enabled=True), str(tmp_path))

    assert list((tmp_path / ".git").iterdir()) == []
