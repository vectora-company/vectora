"""Testes unitários para o planejador de contexto e memória explícita."""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.chat.context.context_compaction import _message_tokens
from backend.chat.context.context_planner import (
    ContextPlanner,
    compute_transcript_hash,
    plan_context,
)
from backend.conversations.types.message import ContentBlock, MessageRole, VMessage
from backend.memory.memory_store import MemoryConflictError, MemoryStore


def _msg(role: MessageRole, text: str) -> VMessage:
    """Executa a operação  msg."""
    return VMessage(role=role, content=[ContentBlock(kind="text", text=text)])


def test_transcript_hash_consistency() -> None:
    messages = [_msg(MessageRole.USER, "hello"), _msg(MessageRole.ASSISTANT, "world")]
    same = [_msg(MessageRole.USER, "hello"), _msg(MessageRole.ASSISTANT, "world")]
    changed = [_msg(MessageRole.USER, "hello"), _msg(MessageRole.ASSISTANT, "other")]

    assert compute_transcript_hash(messages) == compute_transcript_hash(same)
    assert compute_transcript_hash(messages) != compute_transcript_hash(changed)


def test_context_compaction_keeps_system_and_current_turn_without_old_prose() -> None:
    old_request = "OLD_REQUEST " + "an old request " * 300
    messages = [
        _msg(MessageRole.SYSTEM, "system rules"),
        _msg(MessageRole.USER, old_request),
        _msg(MessageRole.ASSISTANT, "old answer " * 300),
        _msg(MessageRole.USER, "CURRENT_REQUEST"),
    ]

    planned = ContextPlanner().plan_context(messages, max_tokens=40)
    projected_text = " ".join(message.text() for message in planned.messages)

    assert planned.messages[0].role is MessageRole.SYSTEM
    assert planned.messages[-1].text() == "CURRENT_REQUEST"
    assert "OLD_REQUEST" not in projected_text
    assert "old answer" not in projected_text
    assert any(message.text() == "[Context compacted]" for message in planned.messages)
    assert planned.manifest.compacted is True


def test_context_compaction_keeps_tool_call_and_result_as_one_unit() -> None:
    from backend.conversations.types.message import ToolCall

    tool_call = VMessage(
        role=MessageRole.ASSISTANT,
        tool_calls=[ToolCall(id="call-1", name="file_read", args={"path": "a"})],
    )
    tool_result = VMessage(
        role=MessageRole.TOOL,
        tool_call_id="call-1",
        content=[ContentBlock(kind="text", text="file contents")],
    )
    messages = [
        _msg(MessageRole.USER, "old request " * 100),
        tool_call,
        tool_result,
        _msg(MessageRole.USER, "current request"),
    ]

    compacted = ContextPlanner().plan_context(messages, max_tokens=32).messages

    assert [message.role for message in compacted[-3:]] == [
        MessageRole.ASSISTANT,
        MessageRole.TOOL,
        MessageRole.USER,
    ]
    assert compacted[-2].tool_call_id == "call-1"


def test_context_compaction_drops_oversized_user_unit_with_explicit_marker() -> None:
    latest = _msg(MessageRole.USER, "request " * 2_000)
    planned = ContextPlanner().plan_context(
        [_msg(MessageRole.SYSTEM, "rules"), latest], max_tokens=32
    )

    assert planned.messages[0].role is MessageRole.SYSTEM
    assert planned.messages[-1].text().startswith("request")
    assert "[mensagem truncada pelo orçamento]" in planned.messages[-1].text()
    assert sum(_message_tokens(message) for message in planned.messages) <= 32


def test_context_manifest_marks_compaction_without_rewriting_the_history() -> None:
    messages = [
        _msg(MessageRole.SYSTEM, "rules"),
        _msg(MessageRole.USER, "old request " * 200),
        _msg(MessageRole.ASSISTANT, "old answer " * 200),
        _msg(MessageRole.USER, "current request"),
    ]

    planned = ContextPlanner().plan_context(messages, max_tokens=40)

    assert planned.manifest.compacted is True
    assert planned.manifest.to_evidence_entry()["compacted"] is True
    assert planned.transcript_hash == compute_transcript_hash(messages)


def test_memory_store_writes_are_idempotent_and_conflicts_are_explicit() -> None:
    """Verifica o comportamento de memory store writes are idempotent and conflicts are explicit."""
    store = MemoryStore()
    first = store.store(
        "decision-1",
        domain="project",
        scope_id="ws-1",
        content="usar uv",
        provenance="AGENTS.md",
    )
    assert (
        store.store(
            "decision-1",
            domain="project",
            scope_id="ws-1",
            content="usar uv",
            provenance="AGENTS.md",
        )
        is first
    )
    with pytest.raises(MemoryConflictError):
        store.store(
            "decision-1",
            domain="project",
            scope_id="ws-1",
            content="usar poetry",
            provenance="AGENTS.md",
        )
    assert store.metrics()["idempotent_writes"] == 1
    assert store.metrics()["conflicts"] == 1


def test_memory_store_honors_explicit_invalidation() -> None:
    """A invalidação atua sobre o ID informado, sem busca por relevância."""
    store = MemoryStore()
    store.store(
        "old",
        domain="project",
        scope_id="ws-1",
        content="usar Python no backend",
        importance=0.2,
        confidence=0.5,
    )
    store.store(
        "preferred",
        domain="project",
        scope_id="ws-1",
        content="usar Python com uv no backend",
        importance=0.9,
        confidence=1.0,
    )
    assert store.invalidate("preferred") is True
    assert store.invalidate("preferred") is False


def test_memory_store_expiry_is_reversible_only_by_new_version() -> None:
    """Verifica o comportamento de memory store expiry is reversible only by new version."""
    store = MemoryStore()
    store.store(
        "temporary",
        domain="session",
        scope_id="thread-1",
        content="contexto transitório",
        valid_until="2020-01-01T00:00:00+00:00",
    )
    assert store.expire(before="2021-01-01T00:00:00+00:00") == 0
    assert (
        store.store(
            "temporary-v2",
            domain="session",
            scope_id="thread-1",
            content="contexto atualizado",
            supersedes_id="temporary",
        ).supersedes_id
        == "temporary"
    )


def test_memory_store_conflicts_when_expiry_or_confidence_changes() -> None:
    """Verifica o comportamento de memory store conflicts when expiry or confidence changes."""
    store = MemoryStore()
    store.store(
        "versioned",
        domain="project",
        scope_id="ws-1",
        content="regra",
        confidence=0.8,
        valid_until="2030-01-01T00:00:00-03:00",
    )
    with pytest.raises(MemoryConflictError):
        store.store(
            "versioned",
            domain="project",
            scope_id="ws-1",
            content="regra",
            confidence=0.9,
            valid_until="2030-01-01T03:00:00Z",
        )


def test_memory_store_persists_across_instances_and_keeps_idempotence(
    tmp_path: Path,
) -> None:
    """Verifica o comportamento de memory store persists across instances and keeps idempotence."""
    path = tmp_path / "context-memory.db"
    first = MemoryStore(path)
    record = first.store(
        "durable-1",
        domain="project",
        scope_id="workspace-1",
        content="Use o storage completo",
        provenance="test",
        metadata={"source": "fixture"},
    )

    second = MemoryStore(path)
    loaded = second._records[record.id]
    assert loaded.content == record.content
    assert (
        second.store(
            "durable-1",
            domain="project",
            scope_id="workspace-1",
            content="Use o storage completo",
            provenance="test",
            metadata={"source": "fixture"},
        )
        is loaded
    )
    assert second.metrics()["idempotent_writes"] == 1


def test_memory_store_persistence_keeps_expiry_auditable(tmp_path: Path) -> None:
    """Verifica o comportamento de memory store persistence keeps expiry auditable."""
    path = tmp_path / "context-memory.db"
    store = MemoryStore(path)
    store.store(
        "expired-1",
        domain="session",
        scope_id="thread-1",
        content="temporary",
        valid_until="2030-01-01T00:00:00+00:00",
    )
    assert store.expire(before="2031-01-01T00:00:00+00:00") == 1
    MemoryStore(path)
    with store._connect() as connection:
        row = connection.execute(
            "SELECT invalidated_at FROM context_memory_records WHERE record_id = ?",
            ("expired-1",),
        ).fetchone()
    assert row is not None and row["invalidated_at"]


def test_memory_store_persistent_expiry_compares_offsets_as_instants(
    tmp_path: Path,
) -> None:
    """Verifica o comportamento de memory store persistent expiry compares offsets as instants."""
    path = tmp_path / "context-memory-offset.db"
    store = MemoryStore(path)
    store.store(
        "offset-1",
        domain="session",
        scope_id="thread-1",
        content="offset-aware",
        valid_until="2030-01-01T00:30:00-03:00",
    )
    assert store.expire(before="2030-01-01T02:00:00Z") == 0
    assert store.expire(before="2030-01-01T04:00:00Z") == 1
    assert MemoryStore(path)._records["offset-1"].active is False


def test_memory_store_expiry_is_batched_and_rejects_invalid_batch(
    tmp_path: Path,
) -> None:
    path = tmp_path / "context-memory-batch.db"
    store = MemoryStore(path)
    for index in range(3):
        store.store(
            f"expired-{index}",
            domain="session",
            scope_id="thread-1",
            content="temporary",
            valid_until="2030-01-01T00:00:00+00:00",
        )

    with pytest.raises(ValueError, match="batch_size"):
        store.expire(before="2031-01-01T00:00:00Z", batch_size=0)
    assert store.expire(before="2031-01-01T00:00:00Z", batch_size=2) == 3
    reloaded = MemoryStore(path)
    assert all(not record.active for record in reloaded._records.values())


def test_memory_store_expire_compares_instants_not_iso_text() -> None:
    """Verifica o comportamento de memory store expire compares instants not iso text."""
    store = MemoryStore()
    store.store(
        "instant",
        domain="session",
        scope_id="thread-1",
        content="expira",
        valid_until="2030-01-01T00:30:00-03:00",
    )
    assert store.expire(before="2030-01-01T02:00:00Z") == 0
    assert store.expire(before="2030-01-01T04:00:00Z") == 1


def test_context_planner_compacts_and_marks_manifest() -> None:
    """Verifica que a compactação atualiza somente o manifesto operacional."""
    planner = ContextPlanner()
    messages = [_msg(MessageRole.SYSTEM, "Instruções do sistema")]

    # Adiciona muitas mensagens para estourar o orçamento
    for i in range(50):
        messages.append(_msg(MessageRole.USER, f"Mensagem do usuário {i} " * 20))
        messages.append(_msg(MessageRole.ASSISTANT, f"Resposta do modelo {i} " * 20))

    planned = planner.plan_context(
        messages,
        max_tokens=200,
        enabled=True,
    )

    assert len(planned.messages) < len(messages)
    assert planned.manifest.compacted is True
    assert planned.transcript_hash == compute_transcript_hash(messages)
    assert any(m.role == MessageRole.SYSTEM for m in planned.messages)


def test_context_planner_preserves_latest_user_message_when_over_budget() -> None:
    """Verifica o comportamento de context planner preserves latest user message when over budget."""
    planner = ContextPlanner()
    messages = [
        _msg(MessageRole.SYSTEM, "Instruções do sistema"),
        _msg(MessageRole.USER, "Mensagem antiga 1"),
        _msg(MessageRole.ASSISTANT, "Resposta antiga 1"),
        _msg(MessageRole.USER, "Mensagem do usuário muito grande " * 50),
    ]

    # Orçamento apertado que não comporta a mensagem grande
    planned = planner.plan_context(
        messages,
        max_tokens=50,
        enabled=True,
    )

    # A mensagem mais recente do usuário deve obrigatoriamente estar presente
    assert any("Mensagem do usuário muito grande" in m.text() for m in planned.messages)
    assert planned.messages[-1].text().startswith("Mensagem do usuário muito grande")


def test_context_planner_does_not_reinject_omitted_user_request() -> None:
    """Compaction must not promote omitted user prose into a new instruction."""
    from backend.conversations.types.message import ToolCall

    planner = ContextPlanner()
    old_request = _msg(
        MessageRole.USER,
        "Monte um plano para remover a Godot Workbench e rastrear os commits relacionados.",
    )
    current_call = VMessage(
        role=MessageRole.ASSISTANT,
        tool_calls=[ToolCall(id="current", name="list_dir", args={})],
        finish_reason="tool_calls",
    )
    current_result = VMessage(
        role=MessageRole.TOOL,
        tool_call_id="current",
        content=[ContentBlock(kind="text", text="arquivo.md")],
    )
    planned = planner.plan_context(
        [
            old_request,
            _msg(MessageRole.ASSISTANT, "análise antiga " * 100),
            current_call,
            current_result,
        ],
        max_tokens=40,
    )
    text = " ".join(message.text() for message in planned.messages)
    assert "Godot Workbench" not in text
    assert "arquivo.md" in text


def test_context_compaction_does_not_promote_omitted_turns_to_instructions() -> None:
    planner = ContextPlanner()
    old_request = "PEDIDO_ANTIGO " + (
        "remover o workspace anterior e seus arquivos " * 20
    )
    old_answer = "RESPOSTA_ANTIGA " + (
        "a próxima etapa será alterar aquele workspace " * 20
    )
    messages = [
        _msg(MessageRole.SYSTEM, "Instruções do sistema"),
        _msg(MessageRole.USER, old_request),
        _msg(MessageRole.ASSISTANT, old_answer),
        _msg(MessageRole.USER, "NOVO_PEDIDO_ATUAL"),
    ]

    planned = planner.plan_context(messages, max_tokens=80)

    marker_text = " ".join(
        message.text()
        for message in planned.messages
        if message.role is MessageRole.SYSTEM
    )
    assert "PEDIDO_ANTIGO" not in marker_text
    assert "RESPOSTA_ANTIGA" not in marker_text
    assert planned.messages[-1].text() == "NOVO_PEDIDO_ATUAL"
