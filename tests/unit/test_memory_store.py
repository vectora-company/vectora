"""Regressões de persistência e concorrência lógica do MemoryStore."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.services.memory_store import MemoryConflictError, MemoryStore


def _store_record(store: MemoryStore, *, content: str = "fato") -> None:
    store.store(
        "shared-key",
        "project",
        "workspace-a",
        content,
        provenance="run-1",
    )


def test_persisted_same_key_is_idempotent_across_store_instances(
    tmp_path: Path,
) -> None:
    """Reexecução em outro processo lógico não duplica nem falha."""
    path = tmp_path / "memory.db"
    first = MemoryStore(path)
    second = MemoryStore(path)

    _store_record(first)
    _store_record(second)

    assert second.metrics()["idempotent_writes"] == 1
    assert second._records["shared-key"].content == "fato"


def test_persisted_same_key_with_different_payload_is_conflict(tmp_path: Path) -> None:
    """Uma gravação concorrente divergente não sobrescreve a proveniência."""
    path = tmp_path / "memory.db"
    first = MemoryStore(path)
    second = MemoryStore(path)

    _store_record(first)
    with pytest.raises(MemoryConflictError):
        _store_record(second, content="conteúdo divergente")

    assert second.metrics()["conflicts"] == 1
    assert first._records["shared-key"].content == "fato"


def test_expire_then_purge_invalidated_respects_retention_and_batch(
    tmp_path: Path,
) -> None:
    store = MemoryStore(tmp_path / "memory.db")
    store.store(
        "old",
        "project",
        "workspace-a",
        "old memory",
        valid_until="2020-01-01T00:00:00+00:00",
    )
    store.store("current", "project", "workspace-a", "current memory")

    assert store.expire(before="2021-01-01T00:00:00+00:00") == 1
    assert (
        store.purge_invalidated(before="2021-01-01T00:00:00+00:00", batch_size=1) == 1
    )
    assert store._records["current"].active


def test_purge_invalidated_rejeita_batch_invalido(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="batch_size deve ser positivo"):
        MemoryStore(tmp_path / "memory.db").purge_invalidated(batch_size=0)


def test_memory_authorization_rejects_unauthorized_write() -> None:
    with pytest.raises(PermissionError, match="não autorizado"):
        MemoryStore().store(
            "forbidden",
            "project",
            "workspace-b",
            "segredo",
            authorized_scope_ids={"workspace-a"},
        )
