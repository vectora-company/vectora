"""Formato neutro de uma conversa trazida de (ou levada a) outro agente."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from backend.conversations.types.message import VMessage

#: Agentes cujos arquivos de sessão a Vectora lê e escreve.
TransferSource = Literal["claude_code", "codex"]


@dataclass(slots=True)
class Conversation:
    """Uma conversa completa, já no formato de mensagens da Vectora."""

    source: TransferSource
    session_id: str
    title: str = ""
    cwd: str = ""
    created_at: str = ""
    updated_at: str = ""
    messages: list[VMessage] = field(default_factory=list)
