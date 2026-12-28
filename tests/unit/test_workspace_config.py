"""Testes de src/services/workspace_config.py."""

from __future__ import annotations

from pathlib import Path

import git
import pytest

from backend.files.workspace.workspace_config import (
    WORKSPACE_LOCAL_DIR,
    ensure_workspace_files,
    load_workspace_config,
    workspace_config_path,
)


def test_ensure_workspace_files_creates_toml_and_local_dir(tmp_path: Path) -> None:
    ensure_workspace_files(tmp_path, name="meu-projeto")

    toml_path = workspace_config_path(tmp_path)
    local_dir = tmp_path / WORKSPACE_LOCAL_DIR

    assert toml_path.is_file()
    assert 'name = "meu-projeto"' in toml_path.read_text(encoding="utf-8")
    assert (local_dir / "plans").is_dir()
    assert (local_dir / ".gitignore").read_text(encoding="utf-8") == "*\n"


def test_ensure_workspace_files_is_idempotent(tmp_path: Path) -> None:
    ensure_workspace_files(tmp_path, name="meu-projeto")
    toml_path = workspace_config_path(tmp_path)
    toml_path.write_text("# editado pelo usuário\n", encoding="utf-8")

    ensure_workspace_files(tmp_path, name="meu-projeto")

    assert toml_path.read_text(encoding="utf-8") == "# editado pelo usuário\n"


def test_ensure_migrates_legacy_config_without_removing_it(tmp_path: Path) -> None:
    legacy = tmp_path / "vectora.toml"
    legacy.write_text('[workspace]\nname = "legacy"\n', encoding="utf-8")

    ensure_workspace_files(tmp_path)

    local = workspace_config_path(tmp_path)
    assert local.read_text(encoding="utf-8") == legacy.read_text(encoding="utf-8")
    assert legacy.is_file()
    config = load_workspace_config(tmp_path)
    assert config is not None
    assert config.workspace.name == "legacy"


def test_local_config_has_precedence_over_legacy_config(tmp_path: Path) -> None:
    (tmp_path / "vectora.toml").write_text(
        '[workspace]\nname = "legacy"\n', encoding="utf-8"
    )
    local = workspace_config_path(tmp_path)
    local.parent.mkdir(parents=True)
    local.write_text('[workspace]\nname = "local"\n', encoding="utf-8")

    config = load_workspace_config(tmp_path)

    assert config is not None
    assert config.workspace.name == "local"


def test_migrate_legacy_config_refuses_symlinked_local_directory(
    tmp_path: Path,
) -> None:
    outside = tmp_path.parent / f"{tmp_path.name}-outside"
    outside.mkdir()
    legacy = tmp_path / "vectora.toml"
    legacy.write_text('[workspace]\nname = "legacy"\n', encoding="utf-8")
    try:
        (tmp_path / ".vectora").symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"symlink is unavailable: {exc}")

    ensure_workspace_files(tmp_path)

    assert not (outside / "vectora.toml").exists()
    assert legacy.is_file()


def test_ensure_workspace_files_skips_nonexistent_dir(tmp_path: Path) -> None:
    missing = tmp_path / "does-not-exist"

    ensure_workspace_files(missing, name="x")

    assert not missing.exists()


@pytest.mark.parametrize("cwd", ["", "invalid\x00workspace"])
def test_workspace_config_path_rejects_invalid_roots(cwd: str) -> None:
    with pytest.raises(ValueError, match="workspace root inválido"):
        workspace_config_path(cwd)


def test_ensure_workspace_files_appends_gitignore_entry(tmp_path: Path) -> None:
    (tmp_path / ".gitignore").write_text("node_modules/\n", encoding="utf-8")

    ensure_workspace_files(tmp_path, name="meu-projeto")

    content = (tmp_path / ".gitignore").read_text(encoding="utf-8")
    assert "node_modules/" in content
    assert ".vectora/" in content


def test_workspace_config_is_ignored_by_git(tmp_path: Path) -> None:
    repository = git.Repo.init(tmp_path)

    ensure_workspace_files(tmp_path, name="meu-projeto")

    ignored = repository.git.check_ignore(".vectora/vectora.toml", with_exceptions=True)
    assert ignored == ".vectora/vectora.toml"


def test_ensure_workspace_files_does_not_create_gitignore(tmp_path: Path) -> None:
    ensure_workspace_files(tmp_path, name="meu-projeto")

    assert not (tmp_path / ".gitignore").exists()


def test_ensure_workspace_files_does_not_duplicate_gitignore_entry(
    tmp_path: Path,
) -> None:
    (tmp_path / ".gitignore").write_text(".vectora/\n", encoding="utf-8")

    ensure_workspace_files(tmp_path, name="meu-projeto")

    content = (tmp_path / ".gitignore").read_text(encoding="utf-8")
    assert content.splitlines().count(".vectora/") == 1
    assert "!.vectora/skills.lock.json" in content.splitlines()


def test_load_workspace_config_returns_none_when_missing(tmp_path: Path) -> None:
    assert load_workspace_config(tmp_path) is None


def test_load_workspace_config_rejects_symlink_outside_workspace(
    tmp_path: Path,
) -> None:
    outside = tmp_path.parent / f"{tmp_path.name}-outside.toml"
    outside.write_text('[workspace]\nname = "outside"\n', encoding="utf-8")
    config_path = workspace_config_path(tmp_path)
    config_path.parent.mkdir(parents=True)
    try:
        config_path.symlink_to(outside)
    except OSError as exc:
        import pytest

        pytest.skip(f"symlink is unavailable: {exc}")

    assert load_workspace_config(tmp_path) is None


def test_load_workspace_config_parses_and_resolves_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("MEUPROJETO_POSTGRES_DSN", "postgresql://x/y")
    (tmp_path / "vectora.toml").write_text(
        """
[workspace]
name = "demo"

[storage]
mode = "complete"
postgres_dsn = "${MEUPROJETO_POSTGRES_DSN}"
qdrant_collection = "demo_articles"

[rag]
chunk_size = 500

[agent]
allowed_models = ["claude-sonnet-4-6"]
""",
        encoding="utf-8",
    )

    cfg = load_workspace_config(tmp_path)

    assert cfg is not None
    assert cfg.workspace.name == "demo"
    assert cfg.storage.mode == "complete"
    assert cfg.storage.postgres_dsn == "postgresql://x/y"
    assert cfg.storage.qdrant_collection == "demo_articles"
    assert cfg.rag.chunk_size == 500
    assert cfg.agent.allowed_models == ["claude-sonnet-4-6"]


def test_load_workspace_config_reads_hooks_and_auto_commit(tmp_path: Path) -> None:
    (tmp_path / "vectora.toml").write_text(
        """
[agent]
auto_commit = true

[hooks]
post_file_write = ["ruff format {file}", "prettier --write {file}"]
""",
        encoding="utf-8",
    )

    cfg = load_workspace_config(tmp_path)

    assert cfg is not None
    assert cfg.agent.auto_commit is True
    assert cfg.hooks.post_file_write == [
        "ruff format {file}",
        "prettier --write {file}",
    ]


def test_load_workspace_config_defaults_hooks_and_auto_commit_when_absent(
    tmp_path: Path,
) -> None:
    """Edge — sem [hooks]/[agent].auto_commit no toml, defaults seguros (off)."""
    (tmp_path / "vectora.toml").write_text(
        '[workspace]\nname = "demo"\n', encoding="utf-8"
    )

    cfg = load_workspace_config(tmp_path)

    assert cfg is not None
    assert cfg.agent.auto_commit is False
    assert cfg.hooks.post_file_write == []


def test_load_workspace_config_returns_none_on_invalid_toml(tmp_path: Path) -> None:
    (tmp_path / "vectora.toml").write_text("not valid toml [[[", encoding="utf-8")

    assert load_workspace_config(tmp_path) is None
