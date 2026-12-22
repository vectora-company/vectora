"""Backend-independent protocol discovery."""

from fastapi import APIRouter, Request

from backend.contracts.protocol_v1 import Capabilities, Capability, EngineContracts
from backend.rbac.permissions import has_min_role

router = APIRouter(prefix="/protocol", tags=["protocol"])

# These operations are exposed by the Python application. Runtime configuration
# and per-request authorization are resolved by the owning services.
PYTHON_CAPABILITIES = (
    "chat.stream",
    "chat.cancel",
    "threads.create",
    "workspaces",
    "storage.backup",
)


# Native host operations share the product's role policy even when the Python
# backend does not implement them. Provider credentials are host-owned.
NATIVE_CAPABILITY_ROLES = {
    "engine.contracts": "viewer",
    "engine.context.project_byte_bounded": "member",
    "engine.chat.stream": "admin",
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
                configured=True
                if capability in {"threads.create", "storage.backup"}
                else None,
                authorized=has_min_role(user, "member"),
            )
            for capability in PYTHON_CAPABILITIES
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
