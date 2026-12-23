from __future__ import annotations

import json
from pathlib import Path

import pytest

from backend.chat import agent_audit
from backend.chat.agent_audit import _redact, enabled, record
from backend.conversations.types.message import ContentBlock, MessageRole, VMessage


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


@pytest.mark.parametrize("value", ["", "false", "0", "off", "no"])
def test_enabled_is_false_for_disabled_values(
    monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("VECTORA_AGENT_AUDIT", value)
    assert enabled() is False


def test_record_is_noop_when_disabled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("VECTORA_AGENT_AUDIT", "0")
    monkeypatch.setenv("VECTORA_HOME", str(tmp_path))
    record(
        phase="provider_input",
        thread_id="t",
        run_id=None,
        iteration=1,
        model="m",
        messages=[],
    )
    assert not (tmp_path / "logs").exists()


def test_redact_handles_nested_values_and_secret_keys() -> None:
    value = _redact({"api_key": "secret", "nested": {"items": [1, "ok"]}})
    assert value == {"api_key": "[REDACTED]", "nested": {"items": [1, "ok"]}}


def test_record_does_not_break_turn_when_disk_fails(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("VECTORA_AGENT_AUDIT", "1")
    monkeypatch.setattr(
        agent_audit.Path,
        "mkdir",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("disk full")),
    )
    record(
        phase="provider_input",
        thread_id="t",
        run_id=None,
        iteration=1,
        model="m",
        messages=[],
    )
    assert "agent_audit_write_failed" in caplog.text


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


def test_record_writes_output_hash_and_usage(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("VECTORA_AGENT_AUDIT", "1")
    monkeypatch.setenv("VECTORA_HOME", str(tmp_path))
    output = VMessage(
        role=MessageRole.ASSISTANT,
        content=[ContentBlock(kind="text", text="resultado")],
    )
    record(
        phase="provider_output",
        thread_id="thread",
        run_id="run",
        iteration=2,
        model="test",
        messages=[],
        output=output,
        usage={"input_tokens": 12},
    )
    payload = json.loads((tmp_path / "logs" / "agent-audit.jsonl").read_text())
    assert payload["output"]["role"] == "assistant"
    assert payload["output_hash"]
    assert payload["usage"]["input_tokens"] == 12


def test_record_captures_empty_model_output_and_tool_activity(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("VECTORA_AGENT_AUDIT", "1")
    monkeypatch.setenv("VECTORA_HOME", str(tmp_path))
    output = VMessage(role=MessageRole.ASSISTANT, content=[])
    record(
        phase="provider_output",
        thread_id="thread",
        run_id="run",
        iteration=50,
        model="nine_router:auto",
        messages=[],
        tools=[],
        output=output,
        usage={"input_tokens": 15_270, "output_tokens": 19},
    )

    payload = json.loads((tmp_path / "logs" / "agent-audit.jsonl").read_text())
    assert payload["iteration"] == 50
    assert payload["output"]["content"] == []
    assert payload["usage"]["output_tokens"] == 19
