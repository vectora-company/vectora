"""Privacy and opt-in guarantees for structured interaction auditing."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from backend.chat.http.handlers.autopsy import AutopsyClientEvent
from backend.chat import autopsy


def test_autopsy_is_opt_in_and_strips_url_parameters(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VECTORA_HOME", str(tmp_path))
    monkeypatch.delenv("VECTORA_AGENT_AUDIT", raising=False)
    event = AutopsyClientEvent(
        event_id="click-1",
        timestamp=datetime.now(UTC),
        event="frontend.fetch.start",
        route="/chat?token=private#fragment",
        endpoint="/threads/01234567-1234-1234-1234-123456789abc?key=private",
    )
    autopsy.record_frontend(event)
    assert not autopsy.log_path().exists()
    monkeypatch.setenv("VECTORA_AGENT_AUDIT", "1")
    autopsy.record_frontend(event)
    line = autopsy.log_path().read_text()
    assert "private" not in line
    payload = json.loads(line)
    assert payload["schema_version"] == 1
    assert payload["route"] == "/chat"
    assert payload["endpoint"] == "/threads/{id}"
