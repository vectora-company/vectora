"""Leitores das transcrições JSONL do Claude Code e do Codex.

Só entra o que o usuário viu na conversa: mensagens, chamadas de ferramenta e
resultados. Raciocínio interno, contexto injetado pelo agente, subagentes e
registros de controle ficam de fora. O conteúdo é dado de terceiros: nada nele
é interpretado.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator

from backend.conversations.transfer.model import Conversation, TransferSource
from backend.conversations.types.message import (
    ContentBlock,
    MessageRole,
    ToolCall,
    VMessage,
)
from backend.core.types.contracts import (
    JsonObject,
    JsonValue,
    object_or_empty,
    objects_in,
    text_or_empty,
)

_TOOL_RESULT_LIMIT = 20_000
_TITLE_LIMIT = 80
_TRUNCATED = "\n[truncado na importação]"
_INTERRUPTED = "Sem resultado registrado: a execução foi interrompida."
#: Textos de usuário que o próprio agente escreve na transcrição.
_INJECTED_PREFIXES = (
    "<command-",
    "<local-command-",
    "<environment_context",
    "<user_instructions",
    "<turn_aborted",
    "<permissions",
    "<system-reminder",
    "<task-notification",
    "# AGENTS.md instructions",
)


class TranscriptError(ValueError):
    """O arquivo não contém uma conversa que possa ser importada."""


def _records(lines: Iterable[str]) -> Iterator[JsonObject]:
    """Os objetos de cada linha; uma linha corrompida não invalida as demais."""
    for line in lines:
        try:
            value = json.loads(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            yield value


def _clip(text: str) -> str:
    if len(text) <= _TOOL_RESULT_LIMIT:
        return text
    return text[:_TOOL_RESULT_LIMIT] + _TRUNCATED


def _joined_text(content: JsonValue) -> str:
    """Texto de um conteúdo que pode ser uma string ou uma lista de blocos."""
    if isinstance(content, str):
        return content
    parts = (text_or_empty(block.get("text")) for block in objects_in(content))
    return "\n".join(part for part in parts if part)


def _is_injected(text: str) -> bool:
    return text.lstrip().startswith(_INJECTED_PREFIXES)


class _Builder:
    """Monta o histórico mantendo cada chamada junto do seu resultado."""

    def __init__(self) -> None:
        self.messages: list[VMessage] = []
        self._pending: dict[str, str] = {}
        #: Mensagem de assistente que ainda aceita texto ou chamadas.
        self._open: VMessage | None = None

    def user(self, text: str) -> None:
        if not text.strip() or _is_injected(text):
            return
        self._close_calls()
        self._append(MessageRole.USER, text)
        self._open = None

    def assistant(self, text: str = "", call: ToolCall | None = None) -> None:
        if call is None and not text.strip():
            return
        target = self._open
        if target is None or (text and target.tool_calls):
            self._close_calls()
            target = self._append(MessageRole.ASSISTANT, "")
            self._open = target
        if text:
            joined = f"{target.text()}\n{text}" if target.text() else text
            target.content = [ContentBlock(kind="text", text=joined)]
        if call is not None:
            target.tool_calls.append(call)
            self._pending[call.id] = call.name

    def tool_result(self, call_id: str, text: str, *, is_error: bool = False) -> None:
        name = self._pending.pop(call_id, None)
        if name is None:
            return
        self._open = None
        message = self._append(MessageRole.TOOL, _clip(text))
        message.tool_call_id = call_id
        message.name = name
        message.is_error = is_error

    def finish(self) -> list[VMessage]:
        self._close_calls()
        return self.messages

    def _close_calls(self) -> None:
        for call_id in list(self._pending):
            self.tool_result(call_id, _INTERRUPTED, is_error=True)

    def _append(self, role: MessageRole, text: str) -> VMessage:
        content = [ContentBlock(kind="text", text=text)] if text else []
        message = VMessage(role=role, content=content)
        self.messages.append(message)
        return message


def _stamp(conversation: Conversation, record: JsonObject) -> None:
    timestamp = text_or_empty(record.get("timestamp"))
    if timestamp:
        conversation.created_at = conversation.created_at or timestamp
        conversation.updated_at = timestamp


def _read_claude(lines: Iterable[str]) -> Conversation:
    conversation = Conversation(source="claude_code", session_id="")
    builder = _Builder()
    for record in _records(lines):
        kind = record.get("type")
        if kind == "custom-title":
            conversation.title = text_or_empty(record.get("customTitle"))
            continue
        if kind not in ("user", "assistant"):
            continue
        if any(
            record.get(flag) for flag in ("isMeta", "isSidechain", "isCompactSummary")
        ):
            continue
        conversation.session_id = conversation.session_id or text_or_empty(
            record.get("sessionId")
        )
        conversation.cwd = conversation.cwd or text_or_empty(record.get("cwd"))
        _stamp(conversation, record)
        content = object_or_empty(record.get("message")).get("content")
        if isinstance(content, str):
            if kind == "user":
                builder.user(content)
            else:
                builder.assistant(content)
            continue
        for block in objects_in(content):
            block_type = block.get("type")
            if block_type == "text" and kind == "user":
                builder.user(text_or_empty(block.get("text")))
            elif block_type == "text":
                builder.assistant(text_or_empty(block.get("text")))
            elif block_type == "tool_use" and (
                call_id := text_or_empty(block.get("id"))
            ):
                builder.assistant(
                    call=ToolCall(
                        id=call_id,
                        name=text_or_empty(block.get("name")) or "tool",
                        args=object_or_empty(block.get("input")),
                    )
                )
            elif block_type == "tool_result":
                builder.tool_result(
                    text_or_empty(block.get("tool_use_id")),
                    _joined_text(block.get("content")),
                    is_error=block.get("is_error") is True,
                )
    conversation.messages = builder.finish()
    return conversation


def _codex_args(payload: JsonObject) -> JsonObject:
    raw = payload.get("arguments", payload.get("input"))
    if isinstance(raw, str):
        try:
            decoded = json.loads(raw)
        except ValueError:
            return {"input": raw}
        return decoded if isinstance(decoded, dict) else {"input": raw}
    return object_or_empty(raw)


def _read_codex(lines: Iterable[str]) -> Conversation:
    conversation = Conversation(source="codex", session_id="")
    builder = _Builder()
    for record in _records(lines):
        payload = object_or_empty(record.get("payload"))
        if record.get("type") == "session_meta":
            conversation.session_id = conversation.session_id or text_or_empty(
                payload.get("id")
            )
            conversation.cwd = conversation.cwd or text_or_empty(payload.get("cwd"))
            continue
        if record.get("type") != "response_item":
            continue
        _stamp(conversation, record)
        item = payload.get("type")
        if item == "message":
            body = _joined_text(payload.get("content"))
            if payload.get("role") == "user":
                builder.user(body)
            elif payload.get("role") == "assistant":
                builder.assistant(body)
        elif item in ("function_call", "custom_tool_call"):
            if call_id := text_or_empty(payload.get("call_id")):
                builder.assistant(
                    call=ToolCall(
                        id=call_id,
                        name=text_or_empty(payload.get("name")) or "tool",
                        args=_codex_args(payload),
                    )
                )
        elif item in ("function_call_output", "custom_tool_call_output"):
            builder.tool_result(
                text_or_empty(payload.get("call_id")),
                _joined_text(payload.get("output")),
            )
    conversation.messages = builder.finish()
    return conversation


def parse_transcript(
    source: TransferSource, transcript: str | Iterable[str]
) -> Conversation:
    """A conversa contida no texto ou nas linhas de uma transcrição, ou
    `TranscriptError` se não houver uma."""
    lines = transcript.split("\n") if isinstance(transcript, str) else transcript
    read = _read_claude if source == "claude_code" else _read_codex
    conversation = read(lines)
    first = next((m for m in conversation.messages if m.role is MessageRole.USER), None)
    if first is None or not conversation.session_id:
        raise TranscriptError("o arquivo não contém uma conversa importável")
    if not conversation.title:
        conversation.title = " ".join(first.text().split())[:_TITLE_LIMIT]
    return conversation
