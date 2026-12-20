"""Wire contract and discovery tests."""

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.api.handlers.protocol import router
from backend.contracts.protocol_v1 import Capabilities, EngineContracts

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
    assert all(entry.authorized is None for entry in result.capabilities)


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
