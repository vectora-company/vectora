"""Importação de conversas do Claude Code e do Codex.

    GET  /chat-transfer/sessions  — sessões encontradas nesta máquina
    POST /chat-transfer/import    — importa sessões escolhidas
    POST /chat-transfer/upload    — importa o conteúdo de um arquivo JSONL

A descoberta lê as pastas dos agentes no computador do backend. Com
autenticação, isso é o disco do servidor, então exige administrador; o envio de
arquivo vale para qualquer usuário. O cliente nunca informa um caminho.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from backend.api.handlers import threads
from backend.rbac.permissions import require_min_role
from backend.services.chat_transfer.discovery import (
    MAX_TRANSCRIPT_BYTES,
    LocalSession,
    list_local_sessions,
    read_transcript,
)
from backend.services.chat_transfer.importer import (
    imported_thread_id,
    store_conversation,
)
from backend.services.chat_transfer.model import Conversation, TransferSource
from backend.services.chat_transfer.parsers import TranscriptError, parse_transcript

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat-transfer", tags=["chat-transfer"])

_SOURCES: tuple[TransferSource, ...] = ("claude_code", "codex")


class TransferSessionOut(BaseModel):
    source: TransferSource
    session_id: str
    title: str
    cwd: str
    updated_at: str
    imported: bool


class TransferSessionsResponse(BaseModel):
    sessions: list[TransferSessionOut]


class SessionRef(BaseModel):
    source: TransferSource
    session_id: str = Field(min_length=1, max_length=200)


class ImportSessionsRequest(BaseModel):
    sessions: list[SessionRef] = Field(min_length=1, max_length=200)


class ImportResult(BaseModel):
    source: TransferSource
    session_id: str
    status: Literal["imported", "already_imported", "failed"]
    thread_id: str = ""
    error: str = ""


class ImportSessionsResponse(BaseModel):
    results: list[ImportResult]


class UploadTranscriptRequest(BaseModel):
    source: TransferSource
    content: str = Field(min_length=1, max_length=MAX_TRANSCRIPT_BYTES)


def _require_local_access(request: Request) -> None:
    user = getattr(request.state, "user", None)
    if user is not None:
        require_min_role(user, "admin")


async def _local_sessions() -> list[LocalSession]:
    found: list[LocalSession] = []
    for source in _SOURCES:
        found.extend(await asyncio.to_thread(list_local_sessions, source))
    return sorted(found, key=lambda s: s.updated_at, reverse=True)


def _workspace_for(cwd: str) -> str | None:
    """O workspace registrado na pasta em que a sessão aconteceu, se houver."""
    if not cwd:
        return None
    from backend.workspace.workspace import workspace_registry

    return next((w.id for w in workspace_registry.list_all() if w.cwd == cwd), None)


async def _persist(conversation: Conversation, user_id: str) -> ImportResult:
    workspace_id = _workspace_for(conversation.cwd)
    store = await threads._get_session_store()
    thread_id, created = await store_conversation(
        store, conversation, user_id=user_id, workspace_id=workspace_id
    )
    if created:
        await threads._upsert_session(
            thread_id,
            title=conversation.title,
            workspace_id=workspace_id,
            mode="code",
        )
        await threads._set_message_count(
            thread_id, sum(m.role == "user" for m in conversation.messages)
        )
    return ImportResult(
        source=conversation.source,
        session_id=conversation.session_id,
        status="imported" if created else "already_imported",
        thread_id=thread_id,
    )


@router.get("/sessions", response_model=TransferSessionsResponse)
async def list_sessions(request: Request) -> TransferSessionsResponse:
    _require_local_access(request)
    user_id = threads._user_id(request)
    store = await threads._get_session_store()
    sessions: list[TransferSessionOut] = []
    for local in await _local_sessions():
        thread_id = imported_thread_id(user_id, local.source, local.session_id)
        sessions.append(
            TransferSessionOut(
                source=local.source,
                session_id=local.session_id,
                title=local.title,
                cwd=local.cwd,
                updated_at=local.updated_at,
                imported=await store.get_session(thread_id) is not None,
            )
        )
    return TransferSessionsResponse(sessions=sessions)


@router.post("/import", response_model=ImportSessionsResponse)
async def import_sessions(
    body: ImportSessionsRequest, request: Request
) -> ImportSessionsResponse:
    _require_local_access(request)
    user_id = threads._user_id(request)
    available = {(s.source, s.session_id): s for s in await _local_sessions()}
    results: list[ImportResult] = []
    for ref in body.sessions:
        local = available.get((ref.source, ref.session_id))
        try:
            if local is None:
                raise TranscriptError("sessão não encontrada")
            text = await asyncio.to_thread(read_transcript, local.path)
            conversation = await asyncio.to_thread(parse_transcript, ref.source, text)
            conversation.title = local.title or conversation.title
            results.append(await _persist(conversation, user_id))
        except (TranscriptError, OSError) as exc:
            logger.warning("chat_transfer: falha ao importar %s", ref.session_id)
            results.append(
                ImportResult(
                    source=ref.source,
                    session_id=ref.session_id,
                    status="failed",
                    error=str(exc),
                )
            )
    return ImportSessionsResponse(results=results)


@router.post("/upload", response_model=ImportResult)
async def upload_transcript(
    body: UploadTranscriptRequest, request: Request
) -> ImportResult:
    try:
        conversation = await asyncio.to_thread(
            parse_transcript, body.source, body.content
        )
    except TranscriptError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    # A pasta citada por um arquivo enviado não dá acesso a um workspace.
    conversation.cwd = ""
    return await _persist(conversation, threads._user_id(request))
