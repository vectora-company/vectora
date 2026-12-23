"""Wire contract and discovery tests."""

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.core.http.handlers.protocol import router
from backend.core.contracts.protocol_v1 import Capabilities, EngineContracts

ROOT = Path(__file__).resolve().parents[2]


def test_discovery_matches_wire_contract() -> None:
    app = FastAPI()
    app.include_router(router)
    response = TestClient(app).get("/protocol/capabilities")
    assert response.status_code == 200
    result = Capabilities.model_validate(response.json())
    assert result.protocol_version == "1"
    assert result.backend == "python"
    assert {entry.id for entry in result.capabilities} >= {"chat.stream", "workspaces"}
    assert all(entry.authorized is False for entry in result.capabilities)
    assert all(
        entry.authorized is False
        for entry in result.capabilities
        if entry.id.startswith("engine.")
    )


def test_discovery_rejects_incompatible_payload() -> None:
    with pytest.raises(ValidationError):
        Capabilities.model_validate(
            {"protocol_version": "2", "backend": "python", "capabilities": []}
        )


def test_schema_and_generated_bindings_are_current() -> None:
    from utils.generate_vectora_protocol import generate

    schema = json.loads((ROOT / "protocol/vectora/v1.schema.json").read_text())
    assert schema["$ref"] == "#/$defs/Capabilities"
    for path, expected in generate().items():
        assert path.read_text() == expected, f"Regenerate {path}"


def test_python_reports_no_native_engine() -> None:
    app = FastAPI()
    app.include_router(router)
    response = TestClient(app).get("/protocol/engine/contracts")
    assert response.status_code == 200
    assert EngineContracts.model_validate(response.json()).engine_version is None
    assert response.json()["contracts"] == []


def test_stream_cursor_rejects_negative_sequence() -> None:
    from backend.core.contracts.protocol_v1 import StreamCursor

    with pytest.raises(ValidationError):
        StreamCursor(seq=-1, event_id="run:-1")
    assert StreamCursor(seq=0, event_id="run:0").seq == 0


@pytest.mark.parametrize(
    ("role", "context_allowed", "stream_allowed"),
    [("viewer", False, False), ("member", True, False), ("admin", True, True)],
)
def test_native_capability_roles(
    role: str, context_allowed: bool, stream_allowed: bool
) -> None:
    from types import SimpleNamespace

    from fastapi import Request, Response
    from starlette.middleware.base import RequestResponseEndpoint

    app = FastAPI()

    @app.middleware("http")
    async def identity(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        request.state.user = SimpleNamespace(role=role)
        return await call_next(request)

    app.include_router(router)
    response = TestClient(app).get("/protocol/capabilities")
    capabilities = {
        item["id"]: item["authorized"] for item in response.json()["capabilities"]
    }
    assert capabilities["engine.contracts"] is True
    assert capabilities["engine.context.project_byte_bounded"] is context_allowed
    assert capabilities["engine.chat.stream"] is stream_allowed
