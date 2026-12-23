"""Auditoria legível do ciclo modelo/tools.

O log operacional continua enxuto; este canal opt-in grava o payload efetivo
do provider, a projeção de contexto e a resposta recebida. Segredos são
removidos antes da escrita e cada registro tem hashes para localizar o ponto
em que o contexto mudou.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import cast

from backend.tools.registry import ToolSpec
from backend.core.types.contracts import JsonObject, JsonValue
from backend.conversations.types.message import VMessage

_SECRET = {"token", "secret", "password", "authorization", "api_key", "private_key"}
logger = logging.getLogger(__name__)


def _redact(value: JsonValue, *, key: str = "") -> JsonValue:
    if any(part in key.lower() for part in _SECRET):
        return "[REDACTED]"
    if isinstance(value, Mapping):
        return {str(k): _redact(v, key=str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(item, key=key) for item in value]
    if isinstance(value, str):
        return value
    return value


def _message_payload(message: VMessage) -> JsonObject:
    return cast("JsonObject", _redact(cast("JsonValue", dict(message.to_dict()))))


def _digest(payload: JsonValue) -> str:
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def enabled() -> bool:
    return os.getenv("VECTORA_AGENT_AUDIT", "").lower() in {"1", "true", "yes", "on"}


def _audit_directory() -> Path:
    """Resolve the audit destination without importing the settings singleton."""
    return Path(os.getenv("VECTORA_HOME", str(Path.home() / ".vectora"))) / "logs"


def record(
    *,
    phase: str,
    thread_id: str,
    run_id: str | None,
    iteration: int,
    model: str,
    messages: Sequence[VMessage],
    tools: Sequence[ToolSpec] | None = None,
    output: VMessage | None = None,
    usage: dict[str, int | float] | None = None,
) -> None:
    if not enabled():
        return
    message_payload = [_message_payload(message) for message in messages]
    tool_payload = [spec.name for spec in (tools or [])]
    payload = {
        "timestamp": datetime.now(UTC).isoformat(),
        "phase": phase,
        "thread_id": thread_id,
        "run_id": run_id or "",
        "iteration": iteration,
        "model": model,
        "messages": message_payload,
        "message_count": len(message_payload),
        "context_hash": _digest(cast("JsonValue", message_payload)),
        "tools": tool_payload,
        "tool_count": len(tool_payload),
        "usage": usage or {},
    }
    if output is not None:
        payload["output"] = _message_payload(output)
        payload["output_hash"] = _digest(payload["output"])
    directory = _audit_directory()
    try:
        directory.mkdir(parents=True, exist_ok=True)
        with (directory / "agent-audit.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(payload, ensure_ascii=False) + "\n")
        with (directory / "agent-audit.md").open("a", encoding="utf-8") as stream:
            stream.write(
                f"\n## {payload['timestamp']} — {phase}"
                f"\n- thread: `{thread_id}`  run: `{run_id or '-'}`  iteration: `{iteration}`"
                f"\n- model: `{model}`  messages: `{len(message_payload)}`"
                f"\n- context hash: `{payload['context_hash']}`"
                f"\n\n```json\n{json.dumps(payload, ensure_ascii=False, indent=2)}\n```\n"
            )
        from backend.chat.autopsy import record as record_autopsy

        record_autopsy(
            f"backend.agent.{phase}",
            thread_id=thread_id,
            run_id=run_id or "",
            iteration=iteration,
            model=model,
            message_count=len(message_payload),
            context_hash=payload["context_hash"],
            tools=tool_payload,
            output_hash=str(payload.get("output_hash", "")),
            usage=cast("JsonValue", usage or {}),
        )
    except OSError as exc:
        logger.warning("agent_audit_write_failed: %s", exc)
