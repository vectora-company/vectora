"""Escreve uma conversa no formato do Claude Code, do Codex ou em Markdown."""

from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from backend.conversations.transfer.model import Conversation
from backend.conversations.types.message import MessageRole, VMessage
from backend.core.types.contracts import JsonObject

ExportFormat = Literal["claude_code", "codex", "markdown"]

_NAMESPACE = uuid.UUID("0c0e9a52-3c63-4f0e-8d3a-0a3d6c9b7e21")


@dataclass(frozen=True, slots=True)
class ExportedFile:
    filename: str
    media_type: str
    content: str


def _session_uuid(session_id: str) -> str:
    """Os agentes exigem um UUID; o mesmo chat gera sempre o mesmo."""
    return str(uuid.uuid5(_NAMESPACE, session_id))


def _jsonl(records: list[JsonObject]) -> str:
    return "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in records)


def _claude_records(
    conversation: Conversation, session: str, now: str
) -> list[JsonObject]:
    records: list[JsonObject] = [
        {
            "type": "custom-title",
            "customTitle": conversation.title,
            "sessionId": session,
        }
    ]
    parent: str | None = None
    for index, message in enumerate(conversation.messages):
        record_id = str(uuid.uuid5(_NAMESPACE, f"{session}:{index}"))
        blocks: list[JsonObject] = []
        if message.role is MessageRole.TOOL:
            kind = "user"
            blocks.append(
                {
                    "type": "tool_result",
                    "tool_use_id": message.tool_call_id,
                    "content": message.text(),
                    "is_error": bool(message.is_error),
                }
            )
        else:
            kind = "assistant" if message.role is MessageRole.ASSISTANT else "user"
            if message.text():
                blocks.append({"type": "text", "text": message.text()})
            blocks.extend(
                {"type": "tool_use", "id": c.id, "name": c.name, "input": c.args}
                for c in message.tool_calls
            )
        body: JsonObject = {"role": kind, "content": [*blocks]}
        if kind == "assistant":
            body.update({"id": f"msg_{record_id.replace('-', '')}", "type": "message"})
        records.append(
            {
                "type": kind,
                "uuid": record_id,
                "parentUuid": parent,
                "sessionId": session,
                "cwd": conversation.cwd,
                "timestamp": now,
                "isSidechain": False,
                "userType": "external",
                "message": body,
            }
        )
        parent = record_id
    return records


def _codex_items(message: VMessage) -> list[JsonObject]:
    if message.role is MessageRole.TOOL:
        return [
            {
                "type": "function_call_output",
                "call_id": message.tool_call_id,
                "output": message.text(),
            }
        ]
    items: list[JsonObject] = []
    if message.text():
        role = "assistant" if message.role is MessageRole.ASSISTANT else "user"
        kind = "output_text" if role == "assistant" else "input_text"
        items.append(
            {
                "type": "message",
                "role": role,
                "content": [{"type": kind, "text": message.text()}],
            }
        )
    items.extend(
        {
            "type": "function_call",
            "call_id": call.id,
            "name": call.name,
            "arguments": json.dumps(call.args, ensure_ascii=False),
        }
        for call in message.tool_calls
    )
    return items


def _codex_records(
    conversation: Conversation, session: str, now: str
) -> list[JsonObject]:
    records: list[JsonObject] = [
        {
            "timestamp": now,
            "type": "session_meta",
            "payload": {
                "id": session,
                "timestamp": now,
                "cwd": conversation.cwd,
                "originator": "vectora",
                "cli_version": "0.0.0",
                "source": "cli",
            },
        }
    ]
    for message in conversation.messages:
        records.extend(
            {"timestamp": now, "type": "response_item", "payload": item}
            for item in _codex_items(message)
        )
        # A tela da sessão é montada pelos eventos, não pelos itens de resposta.
        if message.role in (MessageRole.USER, MessageRole.ASSISTANT) and message.text():
            event = (
                "user_message" if message.role is MessageRole.USER else "agent_message"
            )
            records.append(
                {
                    "timestamp": now,
                    "type": "event_msg",
                    "payload": {"type": event, "message": message.text()},
                }
            )
    return records


def _fenced(text: str, language: str = "") -> str:
    longest = max((len(run) for run in re.findall(r"`{3,}", text)), default=2)
    fence = "`" * (longest + 1)
    return f"{fence}{language}\n{text}\n{fence}"


def _markdown(conversation: Conversation) -> str:
    parts = [f"# {conversation.title or 'Conversa'}"]
    headings = {MessageRole.USER: "Usuário", MessageRole.ASSISTANT: "Assistente"}
    for message in conversation.messages:
        if message.role is MessageRole.TOOL:
            parts.append(f"### Resultado de `{message.name or 'ferramenta'}`")
            parts.append(_fenced(message.text()))
            continue
        if heading := headings.get(message.role):
            parts.append(f"## {heading}")
        if message.text():
            parts.append(message.text())
        for call in message.tool_calls:
            parts.append(f"### Chamada de `{call.name}`")
            parts.append(
                _fenced(json.dumps(call.args, ensure_ascii=False, indent=2), "json")
            )
    return "\n\n".join(parts) + "\n"


def export_conversation(
    conversation: Conversation, target: ExportFormat
) -> ExportedFile:
    session = _session_uuid(conversation.session_id)
    now = datetime.now(UTC)
    stamp = now.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    if target == "markdown":
        return ExportedFile(
            f"conversa-{session}.md", "text/markdown", _markdown(conversation)
        )
    if target == "claude_code":
        records = _claude_records(conversation, session, stamp)
        return ExportedFile(f"{session}.jsonl", "application/jsonl", _jsonl(records))
    records = _codex_records(conversation, session, stamp)
    name = f"rollout-{now:%Y-%m-%dT%H-%M-%S}-{session}.jsonl"
    return ExportedFile(name, "application/jsonl", _jsonl(records))
