"""Grava uma conversa importada como uma thread da Vectora."""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backend.conversations.transfer.model import Conversation
    from backend.storage.persistence.native.session_store import SessionStore

_NAMESPACE = uuid.UUID("6f0f5a3e-9a1c-4f0a-9a5e-6b1f6f4c2d10")


def imported_thread_id(user_id: str, source: str, session_id: str) -> str:
    """O mesmo id para a mesma sessão do mesmo usuário: reimportar não duplica."""
    return uuid.uuid5(_NAMESPACE, f"{user_id}\x00{source}\x00{session_id}").hex[:16]


async def store_conversation(
    store: SessionStore,
    conversation: Conversation,
    *,
    user_id: str,
    workspace_id: str | None = None,
    reimport: bool = False,
) -> tuple[str, bool]:
    """Persiste a conversa e devolve ``(thread_id, criada)``.

    Uma sessão já importada fica intacta, inclusive o que o usuário continuou
    nela depois. Uma importação que falha no meio é desfeita, para poder ser
    repetida."""
    thread_id = imported_thread_id(
        user_id, conversation.source, conversation.session_id
    )
    if await store.get_session(thread_id) is not None:
        if not reimport:
            return thread_id, False
        await store.delete_session(thread_id)
    await store.create_session(
        thread_id, user_id=user_id, workspace_id=workspace_id, mode="code"
    )
    try:
        parent: int | None = None
        for message in conversation.messages:
            parent = await store.append_message(
                thread_id, message, parent_message_id=parent
            )
    except Exception:
        await store.delete_session(thread_id)
        raise
    return thread_id, True
