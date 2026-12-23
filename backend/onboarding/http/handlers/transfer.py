"""Transferência portátil com autorização por operação."""

import asyncio
import base64
import binascii

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, JsonValue

from backend.auth.rbac.permissions import has_min_role
from backend.host.http.handlers.admin import require_admin, require_root
from backend.onboarding.transfer.contracts import (
    Contract,
    DataPayload,
    Kind,
    PortableConfig,
    UsersPayload,
)
from backend.onboarding.transfer.envelope import MAX_BYTES, export_file, inspect_file
from backend.onboarding.transfer.service import (
    apply_config,
    apply_users,
    config_for,
    users_for_async,
)

router = APIRouter(prefix="/settings/transfer", tags=["transfer"])


class TransferRequest(Contract):
    file: str = Field(default="", max_length=(MAX_BYTES * 4 // 3) + 8)
    password: str | None = Field(default=None, max_length=1024)
    selected: list[str] = Field(default_factory=list, max_length=10000)
    roles: dict[str, str] = Field(default_factory=dict)
    owners: dict[str, str] = Field(default_factory=dict)
    workspaces: dict[str, str] = Field(default_factory=dict)


def _principal(request: Request, kind: Kind) -> str:
    user = getattr(request.state, "user", None)
    if kind != "config":
        require_admin(user)
    elif user is not None and not has_min_role(user, "member"):
        raise HTTPException(403, "Permissão insuficiente.")
    return getattr(user, "id", None) or "local"


def _decode(value: str) -> bytes:
    try:
        return base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error) as exc:
        raise ValueError("Arquivo inválido.") from exc


def _preview(
    payload: PortableConfig | UsersPayload | DataPayload,
) -> dict[str, JsonValue]:
    """Expõe apenas os metadados necessários para escolher a importação."""
    if isinstance(payload, PortableConfig):
        return dict(payload.model_dump(mode="json", exclude_none=True))
    if isinstance(payload, UsersPayload):
        return {
            "users": [
                {
                    "source_id": u.source_id,
                    "name": u.name,
                    "username": u.username,
                    "proposed_role": u.proposed_role,
                }
                for u in payload.users
            ]
        }
    return {
        "records": [
            {
                "kind": r.kind,
                "source_id": r.source_id,
                "owner": r.owner,
                "workspace": getattr(r, "workspace", None),
            }
            for r in payload.records
        ]
    }


@router.post("/{kind}/export")
async def export_transfer(
    kind: Kind, body: TransferRequest, request: Request
) -> dict[str, str]:
    user_id = _principal(request, kind)
    try:
        if kind == "config":
            payload = await asyncio.to_thread(config_for, user_id)
        elif kind == "users":
            payload = await users_for_async()
        else:
            from backend.onboarding.transfer.data import export_data

            payload = await export_data(user_id)
        result = await asyncio.to_thread(
            export_file, kind, payload, password=body.password
        )
        return {"file": base64.b64encode(result).decode()}
    except ValueError as exc:
        raise HTTPException(422, "Parâmetros de exportação inválidos.") from exc


@router.post("/{kind}/inspect")
async def inspect_transfer(
    kind: Kind, body: TransferRequest, request: Request
) -> dict[str, JsonValue]:
    user_id = _principal(request, kind)
    try:
        payload = await asyncio.to_thread(
            inspect_file, _decode(body.file), kind, password=body.password
        )
        result: dict[str, JsonValue] = {"payload": _preview(payload)}
        result["count"] = (
            len(payload.users)
            if isinstance(payload, UsersPayload)
            else len(payload.records)
            if isinstance(payload, DataPayload)
            else len(payload.model_dump(exclude_none=True))
        )
        if kind == "config":
            result["current"] = (
                await asyncio.to_thread(config_for, user_id)
            ).model_dump(exclude_none=True)
            result["can_apply_timezone"] = has_min_role(
                getattr(request.state, "user", None), "admin"
            )
        return result
    except ValueError as exc:
        raise HTTPException(422, "Arquivo ou senha inválidos.") from exc


@router.post("/{kind}/apply")
async def apply_transfer(
    kind: Kind, body: TransferRequest, request: Request
) -> dict[str, JsonValue]:
    user_id = _principal(request, kind)
    try:
        payload = await asyncio.to_thread(
            inspect_file, _decode(body.file), kind, password=body.password
        )
        if isinstance(payload, PortableConfig):
            if "timezone" in body.selected:
                require_admin(getattr(request.state, "user", None))
            result = await asyncio.to_thread(
                apply_config, user_id, payload, body.selected
            )
            return {"config": result.model_dump(exclude_none=True)}
        if isinstance(payload, UsersPayload):
            user = getattr(request.state, "user", None)
            privileged = any(role in {"admin", "root"} for role in body.roles.values())
            if privileged:
                require_root(user)
            tokens = await asyncio.to_thread(
                apply_users,
                payload,
                body.roles,
                allow_privileged=privileged,
                actor_id=user_id,
            )
            return {"invitations": dict(tokens)}
        from backend.auth.rbac.auth import list_users
        from backend.chat.agent_factory import get_session_store
        from backend.onboarding.transfer.data import apply_data

        if any(owner != user_id for owner in body.owners.values()):
            require_root(getattr(request.state, "user", None))
        await get_session_store()
        allowed = {u.id for u in await list_users()} | {user_id}
        mapping = await asyncio.to_thread(
            apply_data, payload, body.owners, body.workspaces, allowed
        )
        return {"mapping": dict(mapping)}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class WorkspacePreparation(Contract):
    owner: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=200)


@router.post("/workspaces")
async def prepare_workspace(
    body: WorkspacePreparation, request: Request
) -> dict[str, str]:
    """Cria um destino vazio e não confiável após ação explícita do administrador."""
    import uuid

    from backend.auth.rbac.auth import list_users
    from backend.files.workspace.workspace import WorkspaceRegistry
    from backend.settings import settings

    actor = _principal(request, "data")
    if body.owner != actor:
        require_root(getattr(request.state, "user", None))
    if body.owner not in ({user.id for user in await list_users()} | {actor}):
        raise HTTPException(422, "Proprietário inválido.")
    path = settings.vectora_home / "imported-workspaces" / uuid.uuid4().hex
    path.mkdir(parents=True, exist_ok=False)
    registry = WorkspaceRegistry.instance()
    workspace = registry.create(str(path), trust=False, user_id=body.owner)
    if (
        workspace.trusted
        or workspace.owner_id != body.owner
        or workspace.cwd != str(path)
    ):
        raise HTTPException(409, "Destino deve ser não confiável.")
    registry.rename(workspace.id, body.name)
    return {"id": workspace.id}


@router.get("/destinations")
async def transfer_destinations(request: Request) -> dict[str, JsonValue]:
    """Lista destinos permitidos sem expor caminhos ou e-mails."""
    from backend.auth.rbac.auth import list_users
    from backend.files.workspace.workspace import WorkspaceRegistry

    actor = _principal(request, "data")
    principal = getattr(request.state, "user", None)
    root = has_min_role(principal, "root")
    users = [u for u in await list_users() if root or u.id == actor]
    allowed = {u.id for u in users}
    return {
        "users": [{"id": u.id, "name": u.name or u.username} for u in users],
        "workspaces": [
            {"id": w.id, "name": w.name, "owner": w.owner_id}
            for w in WorkspaceRegistry.instance().list_all()
            if not w.trusted and w.owner_id in allowed
        ],
        "export_scope": "current_user",
    }
