from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.services.agent_audit import record
from backend.vtypes.message import ContentBlock, MessageRole, VMessage


def test_record_is_opt_in(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("VECTORA_AGENT_AUDIT", "1")
    monkeypatch.setenv("VECTORA_HOME", str(tmp_path))
    message = VMessage(
        role=MessageRole.USER,
        content=[ContentBlock(kind="text", text="pedido longo")],
    )
    record(
        phase="provider_input",
        thread_id="thread",
        run_id="run",
        iteration=1,
        model="test",
        messages=[message],
        tools=[],
    )
    line = (tmp_path / "logs" / "agent-audit.jsonl").read_text().splitlines()[0]
    payload = json.loads(line)
    assert payload["context_hash"]
    assert payload["messages"][0]["role"] == "user"
    assert (tmp_path / "logs" / "agent-audit.md").exists()


def test_record_preserves_message_text_as_auditable_payload(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("VECTORA_AGENT_AUDIT", "true")
    monkeypatch.setenv("VECTORA_HOME", str(tmp_path))
    message = VMessage(
        role=MessageRole.USER,
        content=[ContentBlock(kind="text", text='{"api_key":"secret"}')],
    )
    record(
        phase="provider_output",
        thread_id="thread",
        run_id=None,
        iteration=1,
        model="test",
        messages=[message],
    )
    text = (tmp_path / "logs" / "agent-audit.jsonl").read_text()
    assert "secret" in text
    assert "api_key" in text
