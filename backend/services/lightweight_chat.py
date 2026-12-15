"""Compact prompt path for plain social turns that need no agent tools."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from backend.vtypes.message import MessageRole, VMessage, text_message

_SOCIAL_TURNS = frozenset(
    {
        "oi",
        "ola",
        "oi tudo bem",
        "ola tudo bem",
        "tudo bem",
        "tudo bem com voce",
        "tudo certo",
        "bom dia",
        "boa tarde",
        "boa noite",
        "como vai",
        "e voce",
        "obrigado",
        "obrigada",
        "valeu",
    }
)
_LIGHTWEIGHT_SYSTEM_PROMPT = (
    "Converse de forma breve e amigável no idioma do usuário. Não use ferramentas."
)


def _normalize_social_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value).casefold()
    unaccented = "".join(char for char in normalized if not unicodedata.combining(char))
    return " ".join(re.sub(r"[^\w\s]", " ", unaccented).split())


def compact_social_turn(messages: Sequence[VMessage]) -> list[VMessage] | None:
    """Use a tiny tool-free prompt only when the whole transcript is small talk.

    Returning ``None`` leaves regular agent turns untouched. Messages with
    attachments or prior tool activity never take this path.
    """
    user_messages = [
        message for message in messages if message.role is MessageRole.USER
    ]
    if not user_messages:
        return None
    if any(
        message.role is MessageRole.TOOL or message.tool_calls for message in messages
    ):
        return None
    if any(
        not message.content or any(block.kind != "text" for block in message.content)
        for message in user_messages
    ):
        return None
    if any(
        len(message.model_text()) > 80
        or _normalize_social_text(message.model_text()) not in _SOCIAL_TURNS
        for message in user_messages
    ):
        return None

    conversational_history = [
        message for message in messages if message.role is not MessageRole.SYSTEM
    ][-4:]
    if any(len(message.model_text()) > 600 for message in conversational_history):
        return None
    return [
        text_message(MessageRole.SYSTEM, _LIGHTWEIGHT_SYSTEM_PROMPT),
        *conversational_history,
    ]
