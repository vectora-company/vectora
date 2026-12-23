"""Planejador determinístico do histórico e orçamento de contexto."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from backend.chat.context.context_compaction import (
    _message_tokens,
    compact_messages,
    count_previews_for,
)
from backend.chat.context.context_manifest import ContextBlock, ContextManifest
from backend.conversations.types.message import MessageRole, VMessage
from backend.tools.policy_compiler import PolicySnapshot


def compute_transcript_hash(messages: list[VMessage]) -> str:
    """Calcula o hash SHA-256 estável da sequência de mensagens."""
    h = hashlib.sha256()
    for message in messages:
        payload = json.dumps(
            message.to_dict(),
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        h.update(len(payload).to_bytes(8, byteorder="big"))
        h.update(payload)
    return h.hexdigest()


@dataclass
class PlannedContext:
    """Histórico enviado ao modelo e metadados de orçamento."""

    messages: list[VMessage]
    manifest: ContextManifest
    transcript_hash: str
    untrusted_content: bool = False


class ContextPlanner:
    """Aplica a compactação causal comum sem reconstruir o conteúdo omitido."""

    def plan_context(
        self,
        messages: list[VMessage],
        *,
        max_tokens: int,
        enabled: bool = True,
        policy_snapshot: PolicySnapshot | None = None,
    ) -> PlannedContext:
        transcript_hash = compute_transcript_hash(messages)
        is_untrusted = policy_snapshot.untrusted_content if policy_snapshot else False
        selected = compact_messages(
            messages,
            max_tokens=max_tokens,
            enabled=enabled,
        )
        tokens_after = sum(_message_tokens(message) for message in selected)
        was_compacted = selected != messages
        system_tokens = sum(
            _message_tokens(message)
            for message in selected
            if message.role is MessageRole.SYSTEM
        )
        history_tokens = tokens_after - system_tokens
        manifest = ContextManifest(
            blocks=[
                ContextBlock(
                    domain="system",
                    title="Instruções de sistema",
                    token_count=system_tokens,
                    reason="Mensagens de sistema preservadas integralmente",
                    untrusted_content=is_untrusted,
                ),
                ContextBlock(
                    domain="short_term",
                    title="Transcript compacto"
                    if was_compacted
                    else "Transcript completo",
                    token_count=history_tokens,
                    reason=(
                        "Compactação causal por orçamento de tokens"
                        if was_compacted
                        else "Histórico integral dentro do orçamento"
                    ),
                    untrusted_content=is_untrusted,
                ),
            ],
            total_tokens=tokens_after,
            untrusted_content=is_untrusted,
            compacted=was_compacted,
        )
        return PlannedContext(
            messages=selected,
            manifest=manifest,
            transcript_hash=transcript_hash,
            untrusted_content=is_untrusted,
        )


_DEFAULT_PLANNER = ContextPlanner()


def plan_context(
    messages: list[VMessage],
    *,
    max_tokens: int,
    enabled: bool = True,
    policy_snapshot: PolicySnapshot | None = None,
    model: str | None = None,
) -> PlannedContext:
    """Planeja o histórico, contabilizando as mídias previstas do turno."""
    with count_previews_for(messages, model):
        return _DEFAULT_PLANNER.plan_context(
            messages,
            max_tokens=max_tokens,
            enabled=enabled,
            policy_snapshot=policy_snapshot,
        )
