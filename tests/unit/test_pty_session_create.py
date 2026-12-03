"""Sandbox — PtySession.create() com `policy`: o terminal interativo
do usuário compartilha a MESMA política jailada (bwrap) que `terminal`/
`file_write` da mesma workspace quando `[sandbox]` está habilitado.
"""

from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from backend.sandbox.policy import SandboxPolicy
from backend.services import pty_session as pty_mod
from backend.services.pty_session import PtySession


class _FakeSpawnedProc:
    def isalive(self) -> bool:
        return True


def test_terminal_environment_does_not_inherit_vectora_development_venv() -> None:
    project_root = Path("/workspace/vectora").resolve()
    venv = project_root / ".venv"
    inherited = {
        "PATH": f"{venv / 'bin'}:/usr/bin:/bin",
        "VIRTUAL_ENV": str(venv),
        "HOME": "/home/user",
    }

    result = pty_mod._terminal_environment(
        inherited,
        {},
        project_root=project_root,
        python_prefix=str(venv),
    )

    assert "VIRTUAL_ENV" not in result
    assert result["PATH"] == "/usr/bin:/bin"
    assert result["HOME"] == "/home/user"


def test_terminal_environment_preserves_explicit_workspace_overrides() -> None:
    project_root = Path("/workspace/vectora").resolve()
    venv = project_root / ".venv"
    inherited = {
        "PATH": f"{venv / 'bin'}:/usr/bin:/bin",
        "VIRTUAL_ENV": str(venv),
        "HOME": "/home/user",
    }
    override = {
        "PATH": "/workspace/project/.venv/bin:/usr/bin:/bin",
        "VIRTUAL_ENV": "/workspace/project/.venv",
    }

    result = pty_mod._terminal_environment(
        inherited,
        override,
        project_root=project_root,
        python_prefix=str(venv),
    )

    assert result["VIRTUAL_ENV"] == override["VIRTUAL_ENV"]
    assert result["PATH"] == override["PATH"]


def test_terminal_environment_keeps_a_different_user_venv() -> None:
    project_root = Path("/workspace/vectora").resolve()
    user_venv = Path("/home/user/.venvs/project")
    inherited = {
        "PATH": f"{user_venv / 'bin'}:/usr/bin:/bin",
        "VIRTUAL_ENV": str(user_venv),
    }

    result = pty_mod._terminal_environment(
        inherited,
        {},
        project_root=project_root,
        python_prefix=str(user_venv),
    )

    assert result == inherited


@pytest.fixture(autouse=True)
def _fake_backend(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Substitui `_Backend.spawn` por um fake que captura o argv/cwd/env
    recebidos, sem depender de pywinpty/ptyprocess reais instalados."""
    spawn_mock = MagicMock(return_value=_FakeSpawnedProc())
    fake_backend = MagicMock()
    fake_backend.spawn = spawn_mock
    monkeypatch.setattr(pty_mod, "_Backend", fake_backend)
    monkeypatch.setattr(pty_mod.asyncio, "create_task", lambda *_a, **_k: MagicMock())
    return spawn_mock


def test_sem_policy_spawna_shell_padrao_sem_bwrap(
    _fake_backend: MagicMock, tmp_path: Path
) -> None:
    session = PtySession.create(
        terminal_id="t1", workspace_id="ws-1", thread_id="th-1", cwd=str(tmp_path)
    )

    cmd = _fake_backend.call_args[0][0]
    assert cmd[0] != "bwrap"
    assert isinstance(session, PtySession)


def test_create_nao_passa_venv_do_backend_ao_shell(
    _fake_backend: MagicMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_root = Path(pty_mod.__file__).resolve().parents[2]
    venv = project_root / ".venv"
    monkeypatch.setattr(pty_mod.sys, "prefix", str(venv))
    monkeypatch.setenv("VIRTUAL_ENV", str(venv))
    monkeypatch.setenv("PATH", f"{venv / 'bin'}:/usr/bin:/bin")

    PtySession.create(
        terminal_id="t1", workspace_id="ws-1", thread_id="th-1", cwd=str(tmp_path)
    )

    spawned_env = _fake_backend.call_args.kwargs["env"]
    assert "VIRTUAL_ENV" not in spawned_env
    assert spawned_env["PATH"] == "/usr/bin:/bin"


def test_shell_configurado_inexistente_usa_shell_posix_disponivel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    available_shells = {"bash": None, "sh": "/bin/sh"}
    monkeypatch.setattr(pty_mod, "_IS_WINDOWS", False)
    monkeypatch.setenv("SHELL", "/missing/configured-shell")
    monkeypatch.setattr(
        pty_mod.shutil,
        "which",
        available_shells.get,
    )

    assert pty_mod._default_shell() == ["/bin/sh"]


def test_policy_desabilitada_nao_envolve_com_bwrap(
    _fake_backend: MagicMock, tmp_path: Path
) -> None:
    PtySession.create(
        terminal_id="t1",
        workspace_id="ws-1",
        thread_id="th-1",
        cwd=str(tmp_path),
        policy=SandboxPolicy(enabled=False),
    )

    cmd = _fake_backend.call_args[0][0]
    assert cmd[0] != "bwrap"


def test_policy_habilitada_backend_local_com_bwrap_disponivel_envolve_argv(
    _fake_backend: MagicMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil

    monkeypatch.setattr(shutil, "which", lambda _name: "/usr/bin/bwrap")

    PtySession.create(
        terminal_id="t1",
        workspace_id="ws-1",
        thread_id="th-1",
        cwd=str(tmp_path),
        policy=SandboxPolicy(enabled=True, backend="local"),
    )

    cmd = _fake_backend.call_args[0][0]
    # O lançador do host põe o filtro seccomp no `bwrap`; por dentro, o jail é
    # endurecido (rlimits, no_new_privs e Landlock) antes do shell.
    assert cmd[:4] == [sys.executable, "-m", "backend.sandbox.jail_exec", "--"]
    assert cmd[4] == "bwrap"
    assert str(tmp_path) in cmd
    assert "--harden" in cmd


def test_policy_habilitada_sem_bwrap_no_sistema_falha_com_mensagem_clara(
    _fake_backend: MagicMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil

    monkeypatch.setattr(shutil, "which", lambda _name: None)

    with pytest.raises(RuntimeError, match="bwrap"):
        PtySession.create(
            terminal_id="t1",
            workspace_id="ws-1",
            thread_id="th-1",
            cwd=str(tmp_path),
            policy=SandboxPolicy(enabled=True, backend="local"),
        )

    _fake_backend.assert_not_called()


def test_policy_habilitada_backend_nao_local_falha_com_mensagem_clara(
    _fake_backend: MagicMock, tmp_path: Path
) -> None:
    with pytest.raises(RuntimeError, match="docker"):
        PtySession.create(
            terminal_id="t1",
            workspace_id="ws-1",
            thread_id="th-1",
            cwd=str(tmp_path),
            policy=SandboxPolicy(enabled=True, backend="docker"),
        )

    _fake_backend.assert_not_called()


def test_isolamento_exigido_faz_o_terminal_exigir_o_seccomp(
    _fake_backend: MagicMock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import shutil

    monkeypatch.setattr(shutil, "which", lambda _name: "/usr/bin/bwrap")

    PtySession.create(
        terminal_id="t1",
        workspace_id="ws-1",
        thread_id="th-1",
        cwd=str(tmp_path),
        policy=SandboxPolicy(
            enabled=True, backend="local", require_full_isolation=True
        ),
    )

    cmd = _fake_backend.call_args[0][0]
    assert cmd[3:6] == ["--require-seccomp", "--", "bwrap"]
