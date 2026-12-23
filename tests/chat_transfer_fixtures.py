"""Transcrições sintéticas no formato do Claude Code e do Codex."""

from __future__ import annotations

import json
from pathlib import Path

from backend.core.types.contracts import JsonObject

CLAUDE_ID = "11111111-2222-3333-4444-555555555555"
CODEX_ID = "019a0000-0000-7000-8000-000000000001"


def jsonl(records: list[JsonObject]) -> str:
    return "".join(json.dumps(record) + "\n" for record in records)


def _claude(
    kind: str, content: str | list[JsonObject], **extra: str | bool
) -> JsonObject:
    message: JsonObject = {
        "role": kind,
        "content": [*content] if isinstance(content, list) else content,
    }
    if kind == "assistant":
        message["id"] = str(extra.pop("message_id", "msg_1"))
    return {
        "type": kind,
        "sessionId": CLAUDE_ID,
        "cwd": "/home/dev/projeto",
        "timestamp": "2026-11-01T10:00:00.000Z",
        "message": message,
        **extra,
    }


def claude_transcript() -> str:
    return jsonl(
        [
            {
                "type": "custom-title",
                "customTitle": "Corrigir o login",
                "sessionId": CLAUDE_ID,
            },
            _claude("user", "<command-name>/clear</command-name>"),
            _claude("user", "instrução injetada", isMeta=True),
            _claude("user", "corrija o login"),
            _claude("assistant", [{"type": "thinking", "thinking": "segredo"}]),
            _claude("assistant", [{"type": "text", "text": "Vou olhar."}]),
            _claude(
                "assistant",
                [
                    {
                        "type": "tool_use",
                        "id": "t1",
                        "name": "Bash",
                        "input": {"command": "ls"},
                    }
                ],
            ),
            _claude(
                "user",
                [
                    {
                        "type": "tool_result",
                        "tool_use_id": "t1",
                        "content": [{"type": "text", "text": "auth.py"}],
                    }
                ],
            ),
            _claude(
                "assistant", [{"type": "text", "text": "Subagente"}], isSidechain=True
            ),
            _claude(
                "assistant", [{"type": "text", "text": "Pronto."}], message_id="msg_2"
            ),
            _claude(
                "assistant",
                [{"type": "tool_use", "id": "t2", "name": "Read", "input": {}}],
                message_id="msg_3",
            ),
        ]
    )


def _codex(kind: str, payload: JsonObject) -> JsonObject:
    return {"type": kind, "timestamp": "2026-11-02T09:00:00.000Z", "payload": payload}


def _codex_message(role: str, text: str) -> JsonObject:
    kind = "output_text" if role == "assistant" else "input_text"
    return _codex(
        "response_item",
        {"type": "message", "role": role, "content": [{"type": kind, "text": text}]},
    )


def codex_transcript() -> str:
    return jsonl(
        [
            _codex("session_meta", {"id": CODEX_ID, "cwd": "/home/dev/projeto"}),
            _codex_message("developer", "regras internas"),
            _codex_message("user", "<environment_context>x</environment_context>"),
            _codex_message("user", "rode os testes"),
            _codex("response_item", {"type": "reasoning", "summary": []}),
            _codex(
                "response_item",
                {
                    "type": "function_call",
                    "call_id": "c1",
                    "name": "shell",
                    "arguments": '{"cmd": "pytest"}',
                },
            ),
            _codex(
                "response_item",
                {
                    "type": "custom_tool_call",
                    "call_id": "c2",
                    "name": "apply_patch",
                    "input": "*** Begin Patch",
                },
            ),
            _codex(
                "response_item",
                {"type": "function_call_output", "call_id": "c1", "output": "2 passed"},
            ),
            _codex(
                "response_item",
                {"type": "custom_tool_call_output", "call_id": "c2", "output": "ok"},
            ),
            _codex(
                "response_item",
                {"type": "function_call_output", "call_id": "orfa", "output": "x"},
            ),
            _codex_message("assistant", "Tudo passou."),
        ]
    )


def write_claude(home: Path) -> Path:
    path = home / ".claude" / "projects" / "-home-dev-projeto" / f"{CLAUDE_ID}.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text(claude_transcript(), encoding="utf-8")
    return path


def write_codex(home: Path) -> Path:
    path = (
        home
        / ".codex"
        / "sessions"
        / "2026"
        / "11"
        / "02"
        / f"rollout-2026-11-02T09-00-00-{CODEX_ID}.jsonl"
    )
    path.parent.mkdir(parents=True)
    path.write_text(codex_transcript(), encoding="utf-8")
    (home / ".codex" / "session_index.jsonl").write_text(
        jsonl([{"id": CODEX_ID, "thread_name": "Rodar testes"}]), encoding="utf-8"
    )
    return path
