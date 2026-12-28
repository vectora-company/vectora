"""Importação e exportação de conversas do Claude Code e do Codex.

    GET  /chat-transfer/sessions  — sessões encontradas nesta máquina
    POST /chat-transfer/import    — importa sessões escolhidas
    POST /chat-transfer/upload    — importa o conteúdo de um arquivo JSONL
    GET  /chat-transfer/export/{thread_id} — baixa a conversa num dos formatos

A descoberta lê as pastas dos agentes no computador do backend. Com
autenticação, isso é o disco do servidor, então exige administrador; o envio de
arquivo vale para qualquer usuário. O cliente nunca informa um caminho.
"""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from backend.auth.rbac.permissions import require_min_role
from backend.conversations.http.handlers import threads
from backend.conversations.transfer.discovery import (
    MAX_UPLOAD_BYTES,
    LocalSession,
    list_local_sessions,
    load_conversation,
)
from backend.conversations.transfer.exporters import ExportFormat, export_conversation
from backend.conversations.transfer.importer import (
    imported_thread_id,
    store_conversation,
)
from backend.conversations.transfer.model import Conversation, TransferSource
from backend.conversations.transfer.parsers import TranscriptError, parse_transcript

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
    reimport: bool = False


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
    content: str = Field(min_length=1, max_length=MAX_UPLOAD_BYTES)


def _require_local_access(request: Request) -> None:
    user = getattr(request.state, "user", None)
    if user is not None:
        require_min_role(user, "admin")


async def _local_sessions() -> list[LocalSession]:
    found: list[LocalSession] = []
    for source in _SOURCES:
        found.extend(await asyncio.to_thread(list_local_sessions, source))
    return sorted(found, key=lambda s: s.updated_at, reverse=True)


def _workspace_for(cwd: str, *, user_id: str | None = None) -> str | None:
    """Resolve e materializa o workspace da pasta da sessão.

    As transcrições do Claude/Codex carregam o diretório do projeto, mas esse
    diretório pode ainda não existir no registro local da Vectora. Antes,
    nesse caso, a conversa era importada como órfã e o projeto desaparecia da
    lista de workspaces. Cada diretório descoberto é uma montagem do projeto;
    ao importar as demais sessões, as outras montagens são materializadas de
    forma idempotente pelo registry.
    """
    if not cwd:
        return None
    from backend.files.workspace.workspace import workspace_registry

    try:
        candidate = Path(cwd).expanduser().resolve(strict=False)
    except (OSError, RuntimeError, ValueError):
        return None
    matches = []
    for workspace in workspace_registry.list_all():
        try:
            root = Path(workspace.cwd).expanduser().resolve(strict=False)
            if candidate == root or candidate.is_relative_to(root):
                matches.append((len(root.parts), workspace.id))
        except (OSError, RuntimeError, ValueError):
            continue
    if matches:
        workspace_id = max(matches)[1]
        workspace_registry.trust(workspace_id, user_id=user_id)
        return workspace_id
    try:
        # O diretório pode estar em um volume removível (ex.: /run/media) e
        # não estar montado durante a importação. Ainda assim o caminho é a
        # identidade do projeto e deve ser preservado para a sessão não virar
        # uma conversa órfã; a validação de existência ocorre quando o usuário
        # tentar abrir/configurar o workspace.
        workspace = workspace_registry.get_or_create(str(candidate))
        workspace_registry.trust(workspace.id, user_id=user_id)
        return workspace.id
    except (OSError, RuntimeError, ValueError) as exc:
        logger.warning(
            "chat_transfer: não foi possível registrar workspace %s: %s", cwd, exc
        )
        return None


async def _persist(
    conversation: Conversation, user_id: str, *, reimport: bool = False
) -> ImportResult:
    workspace_id = _workspace_for(conversation.cwd, user_id=user_id)
    store = await threads._get_session_store()
    thread_id, created = await store_conversation(
        store,
        conversation,
        user_id=user_id,
        workspace_id=workspace_id,
        reimport=reimport,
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
    elif workspace_id:
        # Sessões importadas antes do registro automático de workspaces podem
        # existir como órfãs. Reimportar não é obrigatório para reparar o
        # vínculo: atualizamos apenas os metadados, preservando o histórico.
        await store.create_session(
            thread_id,
            user_id=user_id,
            workspace_id=workspace_id,
            mode="code",
        )
        await threads._upsert_session(
            thread_id,
            title=conversation.title,
            workspace_id=workspace_id,
            mode="code",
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
            conversation = await asyncio.to_thread(load_conversation, local)
            conversation.title = local.title or conversation.title
            results.append(
                await _persist(conversation, user_id, reimport=body.reimport)
            )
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


async def load_thread_conversation(thread_id: str) -> Conversation:
    """A conversa visível de uma thread, a partir do ramo atual."""
    from backend.files.workspace.workspace import workspace_registry

    store = await threads._get_session_store()
    messages = await store.get_history(thread_id)
    title, workspace_id = await threads._thread_title_and_workspace(thread_id)
    workspace = workspace_registry.get(workspace_id) if workspace_id else None
    return Conversation(
        source="claude_code",
        session_id=thread_id,
        title=title,
        cwd=workspace.cwd if workspace else "",
        messages=[m for m in messages if m.role != "system"],
    )


@router.get("/export/{thread_id}", response_class=Response)
async def export_thread(
    thread_id: str,
    request: Request,
    format: ExportFormat = "markdown",  # noqa: A002 — nome do parâmetro da URL
) -> Response:
    await threads._assert_owns_thread(thread_id, request, require_existing=True)
    conversation = await load_thread_conversation(thread_id)
    if not conversation.messages:
        raise HTTPException(status_code=404, detail="conversa sem mensagens")
    file = export_conversation(conversation, format)
    return Response(
        content=file.content,
        media_type=file.media_type,
        headers={"Content-Disposition": f'attachment; filename="{file.filename}"'},
    )
