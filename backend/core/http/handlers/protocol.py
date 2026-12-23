"""Backend-independent protocol discovery."""

from __future__ import annotations

import os
from importlib import import_module
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import APIRouter, Request

from backend.auth.rbac.permissions import has_min_role
from backend.core.contracts.protocol_v1 import Capabilities, Capability, EngineContracts
from backend.settings import settings

if TYPE_CHECKING:
    from backend.auth.types.auth import Principal

router = APIRouter(prefix="/protocol", tags=["protocol"])

# These operations are exposed by the Python application. Runtime configuration
# and per-request authorization are resolved by the owning services.
PYTHON_CAPABILITIES = (
    "chat.stream",
    "chat.cancel",
    "threads.create",
    "workspaces",
)
TRANSFER_ROLES = {
    f"transfer.{kind}.{operation}": ("member" if kind == "config" else "admin")
    for kind in ("config", "users", "data")
    for operation in ("export", "import")
}

TRANSFER_OPERATIONS = {
    "config.export": ("backend.transfer.service", "config_for"),
    "config.import": ("backend.transfer.service", "apply_config"),
    "users.export": ("backend.transfer.service", "users_for_async"),
    "users.import": ("backend.transfer.service", "apply_users"),
    "data.export": ("backend.transfer.data", "export_data"),
    "data.import": ("backend.transfer.data", "apply_data"),
}


def transfer_capability(
    capability: str, role: str, user: Principal | None
) -> Capability:
    """Consulta a operação registrada e a disponibilidade do armazenamento."""
    registration = TRANSFER_OPERATIONS.get(capability.removeprefix("transfer."))
    implemented = False
    installed = False
    try:
        if registration is not None:
            module, operation = registration
            loaded = import_module(module)
            implemented = callable(getattr(loaded, operation, None))
            installed = loaded.__spec__ is not None and implemented
    except ImportError:
        pass
    home: Path = settings.vectora_home
    configured = home.is_dir() and os.access(home, os.W_OK)
    return Capability(
        id=capability,
        implemented=implemented,
        installed=installed,
        configured=configured,
        authorized=has_min_role(user, role),
    )


TRANSFER_ROLES = {
    f"transfer.{kind}.{operation}": ("member" if kind == "config" else "admin")
    for kind in ("config", "users", "data")
    for operation in ("export", "import")
}

TRANSFER_OPERATIONS = {
    "config.export": ("backend.onboarding.transfer.service", "config_for"),
    "config.import": ("backend.onboarding.transfer.service", "apply_config"),
    "users.export": ("backend.onboarding.transfer.service", "users_for_async"),
    "users.import": ("backend.onboarding.transfer.service", "apply_users"),
    "data.export": ("backend.onboarding.transfer.data", "export_data"),
    "data.import": ("backend.onboarding.transfer.data", "apply_data"),
}


def transfer_capability(
    capability: str, role: str, user: Principal | None
) -> Capability:
    """Consulta a operação registrada e a disponibilidade do armazenamento."""
    registration = TRANSFER_OPERATIONS.get(capability.removeprefix("transfer."))
    implemented = False
    installed = False
    try:
        if registration is not None:
            module, operation = registration
            loaded = import_module(module)
            implemented = callable(getattr(loaded, operation, None))
            installed = loaded.__spec__ is not None and implemented
    except ImportError:
        pass
    home: Path = settings.vectora_home
    configured = home.is_dir() and os.access(home, os.W_OK)
    return Capability(
        id=capability,
        implemented=implemented,
        installed=installed,
        configured=configured,
        authorized=has_min_role(user, role),
    )


# Native host operations share the product's role policy even when the Python
# backend does not implement them. Provider credentials are host-owned.
NATIVE_CAPABILITY_ROLES = {
    "engine.contracts": "viewer",
    "engine.context.project_byte_bounded": "member",
    "engine.chat.stream": "admin",
    "settings.preferences.read": "viewer",
    "settings.preferences.write": "viewer",
    "settings.timezone": "admin",
    "settings.rag": "viewer",
    "settings.media_limits": "admin",
    "settings.media_models": "admin",
    "settings.transcription": "admin",
    "settings.image_fallback": "admin",
    "settings.server.read": "admin",
    "settings.server.write": "root",
    "settings.safe_roots": "admin",
    "settings.storage.preferences": "admin",
}


@router.get("/capabilities")
async def get_capabilities(request: Request) -> Capabilities:
    """Describe the protocol surface without assuming runtime readiness or access."""
    user = getattr(request.state, "user", None)
    return Capabilities(
        protocol_version="1",
        backend="python",
        capabilities=[
            Capability(
                id=capability,
                implemented=True,
                installed=True,
                configured=True if capability == "threads.create" else None,
                authorized=has_min_role(user, "member"),
            )
            for capability in PYTHON_CAPABILITIES
        ]
        + [
            transfer_capability(capability, role, user)
            for capability, role in TRANSFER_ROLES.items()
        ]
        + [
            Capability(
                id=capability,
                implemented=False,
                installed=False,
                configured=False,
                authorized=has_min_role(user, role),
            )
            for capability, role in NATIVE_CAPABILITY_ROLES.items()
        ],
    )


@router.get("/engine/contracts")
async def get_engine_contracts() -> EngineContracts:
    """Report the absence of a native Engine in the Python backend."""
    return EngineContracts(engine_version=None, contracts=[])
