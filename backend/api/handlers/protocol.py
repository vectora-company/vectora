"""Backend-independent protocol discovery."""

from fastapi import APIRouter

from backend.contracts.protocol_v1 import Capabilities, Capability

router = APIRouter(prefix="/protocol", tags=["protocol"])

# These operations are exposed by the Python application. Runtime configuration
# and per-request authorization are resolved by the owning services.
PYTHON_CAPABILITIES = ("chat.stream", "chat.cancel", "threads.create", "workspaces")


@router.get("/capabilities")
async def get_capabilities() -> Capabilities:
    """Describe the protocol surface without assuming runtime readiness or access."""
    return Capabilities(
        protocol_version="1",
        backend="python",
        capabilities=[
            Capability(
                id=capability,
                implemented=True,
                installed=None,
                configured=None,
                authorized=None,
            )
            for capability in PYTHON_CAPABILITIES
        ],
    )
