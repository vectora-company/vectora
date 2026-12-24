"""Transferência de registros pertencentes a usuários e workspaces explícitos."""

import base64
import hashlib
import sqlite3
import uuid
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from pydantic import TypeAdapter

from backend.files.assets import Asset, AssetStore, validate_asset_bytes
from backend.files.workspace.workspace import WorkspaceRegistry
from backend.memory.memory_store import get_memory_store
from backend.models.media.media_types import EXTENSION_BY_MIME
from backend.onboarding.transfer.contracts import (
    ArtifactRecord,
    ConversationRecord,
    DataPayload,
    MemoryRecord,
    PortableMessage,
    PortableToolCall,
    WorkspaceRecord,
)
from backend.settings import settings


async def export_data(owner: str) -> DataPayload:
    from backend.chat.agent_factory import get_session_store

    store = await get_session_store()
    records = []
    registry = WorkspaceRegistry.instance()
    workspaces = [ws for ws in registry.list_all() if ws.owner_id == owner]
    workspace_ids = {ws.id for ws in workspaces}
    records.extend(
        WorkspaceRecord(kind="workspace", source_id=ws.id, owner=owner, name=ws.name)
        for ws in workspaces
    )
    sessions = [s for s in await store.list_all_sessions() if s["user_id"] == owner]
    scopes = {s["thread_id"] for s in sessions} | workspace_ids
    for session in sessions:
        if len(await store.list_branch_heads(session["thread_id"], limit=2)) > 1:
            raise ValueError("Conversa com ramificações exige migração específica.")
        messages = await store.get_history(session["thread_id"])
        portable = []
        for message in messages:
            if message.role not in {"user", "assistant", "tool"} or any(
                b.kind != "text"
                and not (b.kind in {"image_url", "media"} and b.asset_id)
                for b in message.content
            ):
                raise ValueError(
                    "Conversa contém mensagens sem representação portátil."
                )
            portable.append(
                PortableMessage.model_validate(
                    {
                        "role": message.role.value,
                        "text": message.text(),
                        "asset_ids": [
                            b.asset_id for b in message.content if b.asset_id
                        ],
                        "tool_calls": [
                            PortableToolCall(id=call.id, name=call.name, args=call.args)
                            for call in message.tool_calls
                        ],
                        "tool_call_id": message.tool_call_id,
                        "name": message.name,
                    }
                )
            )
        workspace = session["workspace_id"]
        if workspace and workspace not in workspace_ids:
            raise ValueError("Workspace da conversa não pertence ao usuário.")
        records.append(
            ConversationRecord(
                kind="conversation",
                source_id=session["thread_id"],
                owner=owner,
                workspace=workspace,
                messages=portable,
            )
        )
    memory = get_memory_store()
    with memory._lock:
        for item in memory._records.values():
            if item.scope_id in scopes and item.active:
                ws_id = (
                    item.scope_id
                    if item.scope_id in workspace_ids
                    else next(
                        (
                            s["workspace_id"]
                            for s in sessions
                            if s["thread_id"] == item.scope_id
                        ),
                        None,
                    )
                )
                records.append(
                    MemoryRecord(
                        kind="memory",
                        source_id=item.id,
                        owner=owner,
                        workspace=ws_id,
                        scope_kind="workspace"
                        if item.scope_id in workspace_ids
                        else "conversation",
                        scope_id=item.scope_id,
                        text=item.content,
                    )
                )
    assets = AssetStore()
    for raw in assets._read().values():
        if raw.get("owner_id") != owner:
            continue
        ws_id = str(raw.get("workspace_id") or "")
        if ws_id and ws_id not in workspace_ids:
            continue
        result = assets.read(str(raw["id"]), owner_id=owner, workspace_id=ws_id)
        if result is None:
            raise ValueError("Artefato indisponível.")
        item, content = result
        records.append(
            ArtifactRecord.model_validate(
                {
                    "kind": "artifact",
                    "source_id": item.id,
                    "owner": owner,
                    "workspace": ws_id or None,
                    "media_type": item.mime_type,
                    "content_base64": base64.b64encode(content).decode(),
                    "conversation": item.thread_id or None,
                }
            )
        )
    return DataPayload.model_validate({"records": [r.model_dump() for r in records]})


def apply_data(
    payload: DataPayload,
    owners: dict[str, str],
    workspaces: dict[str, str],
    allowed_owners: set[str],
) -> dict[str, str]:
    """Insere novos registros. Nenhum identificador ou caminho de origem é reutilizado."""
    registry = WorkspaceRegistry.instance()
    ids = [record.source_id for record in payload.records]
    if len(ids) != len(set(ids)):
        raise ValueError("Identificadores duplicados.")
    for record in payload.records:
        if record.owner not in owners or owners[record.owner] not in allowed_owners:
            raise ValueError("Mapeamento de proprietário inválido.")
        source_ws = (
            record.source_id
            if isinstance(record, WorkspaceRecord)
            else record.workspace
        )
        if source_ws is not None:
            target = registry.get(workspaces.get(source_ws, ""))
            if (
                target is None
                or target.trusted
                or target.owner_id != owners[record.owner]
            ):
                raise ValueError(
                    "Mapeie cada workspace para um workspace de destino não confiável do proprietário."
                )
    by_id = {record.source_id: record for record in payload.records}
    for record in payload.records:
        if isinstance(record, MemoryRecord):
            scope = by_id.get(record.scope_id)
            expected = (
                WorkspaceRecord
                if record.scope_kind == "workspace"
                else ConversationRecord
            )
            if not isinstance(scope, expected) or scope.owner != record.owner:
                raise ValueError("Escopo de memória inválido.")
    for record in payload.records:
        if isinstance(record, ArtifactRecord) and record.conversation:
            conversation = by_id.get(record.conversation)
            if (
                not isinstance(conversation, ConversationRecord)
                or conversation.owner != record.owner
            ):
                raise ValueError("Conversa do artefato inválida.")
    artifact_types = {
        key: record.media_type
        for key, record in by_id.items()
        if isinstance(record, ArtifactRecord)
    }
    for record in payload.records:
        if isinstance(record, ConversationRecord):
            for message in record.messages:
                for asset_id in message.asset_ids:
                    asset = by_id.get(asset_id)
                    if (
                        not isinstance(asset, ArtifactRecord)
                        or asset.owner != record.owner
                    ):
                        raise ValueError("Referência de artefato inválida.")
    # Inicializa o armazenamento de memórias antes de abrir a transação.
    memory = get_memory_store()
    assets = AssetStore()
    root = settings.vectora_home / "assets" / "imported"
    root.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC).isoformat()
    mapping = {
        record.source_id: workspaces[record.source_id]
        if isinstance(record, WorkspaceRecord)
        else uuid.uuid4().hex
        for record in payload.records
    }
    created: list[Path] = []
    with memory._lock, assets._locked_index():
        original = assets._read(strict=True)
        index = dict(original)
        index_written = False
        try:
            with sqlite3.connect(
                settings.vectora_home / "sessions.db", timeout=30
            ) as db:
                db.execute(
                    "ATTACH DATABASE ? AS memory",
                    (str(settings.vectora_home / "context-memory.db"),),
                )
                db.execute("BEGIN IMMEDIATE")
                ordered = sorted(
                    payload.records,
                    key=lambda record: (
                        1
                        if isinstance(record, MemoryRecord)
                        else 2
                        if isinstance(record, ArtifactRecord)
                        else 0
                    ),
                )
                for record in ordered:
                    owner = owners[record.owner]
                    if isinstance(record, WorkspaceRecord):
                        mapping[record.source_id] = workspaces[record.source_id]
                        continue
                    target_id = mapping[record.source_id]
                    ws_id = workspaces.get(record.workspace or "", "")
                    if isinstance(record, ConversationRecord):
                        db.execute(
                            "INSERT INTO sessions (thread_id,user_id,workspace_id,mode,permission_mode,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
                            (target_id, owner, ws_id or None, "chat", "ask", now, now),
                        )
                        parent = None
                        for message in record.messages:
                            from backend.conversations.types.message import (
                                ContentBlock,
                                MessageRole,
                                ToolCall,
                                VMessage,
                            )
                            from backend.storage.persistence.native.session_store import (
                                _message_to_row,
                            )

                            native = VMessage(
                                role=MessageRole(message.role),
                                content=[ContentBlock(kind="text", text=message.text)]
                                + [
                                    ContentBlock(
                                        kind="image_url"
                                        if artifact_types[asset_id].startswith("image/")
                                        else "media",
                                        asset_id=mapping[asset_id],
                                    )
                                    for asset_id in message.asset_ids
                                ],
                                tool_calls=[
                                    ToolCall(id=c.id, name=c.name, args=c.args)
                                    for c in message.tool_calls
                                ],
                                tool_call_id=message.tool_call_id,
                                name=message.name,
                            )
                            role, content, calls, call_id, name, error = (
                                _message_to_row(native)
                            )
                            cur = db.execute(
                                "INSERT INTO messages (thread_id,parent_message_id,role,content_json,tool_calls_json,tool_call_id,name,is_error,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                                (
                                    target_id,
                                    parent,
                                    role,
                                    content,
                                    calls,
                                    call_id,
                                    name,
                                    error,
                                    now,
                                ),
                            )
                            parent = cur.lastrowid
                    elif isinstance(record, MemoryRecord):
                        scope_id = mapping.get(record.scope_id)
                        if not scope_id:
                            raise ValueError("Escopo de memória não mapeado.")
                        db.execute(
                            "INSERT INTO memory.context_memory_records (record_id,domain,scope_id,content,importance,trust_level,provenance,created_at,accessed_at,metadata_json,confidence) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                            (
                                target_id,
                                "project"
                                if record.scope_kind == "workspace"
                                else "session",
                                scope_id,
                                record.text,
                                0.5,
                                "untrusted",
                                "portable-import",
                                now,
                                now,
                                "{}",
                                1.0,
                            ),
                        )
                    elif isinstance(record, ArtifactRecord):
                        content_bytes = base64.b64decode(
                            record.content_base64, validate=True
                        )
                        extension = EXTENSION_BY_MIME.get(record.media_type, "")
                        if not extension or not validate_asset_bytes(
                            content_bytes, record.media_type, "artifact" + extension
                        ):
                            raise ValueError("Artefato inválido.")
                        path = root / (target_id + extension)
                        with path.open("xb") as output:
                            created.append(path)
                            output.write(content_bytes)

                        asset = Asset(
                            target_id,
                            str(path),
                            owner,
                            ws_id,
                            mapping.get(record.conversation or "", ""),
                            record.media_type,
                            len(content_bytes),
                            "portable-import",
                            now,
                            hashlib.sha256(content_bytes).hexdigest(),
                        )
                        index[target_id] = asdict(asset)
                if created:
                    assets._write_records(index)
                    index_written = True
                db.commit()
        except Exception:
            if index_written:
                assets._write_records(original)
            for path in created:
                path.unlink(missing_ok=True)
            raise
        # Recarrega a projeção em memória somente após o commit.
        memory._initialize_persistence()
    return mapping
