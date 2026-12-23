"""Authorization and configuration of the Laya connection probe."""

from types import SimpleNamespace

import pytest
from fastapi import FastAPI, Request, Response
from fastapi.testclient import TestClient
from starlette.middleware.base import RequestResponseEndpoint

from backend.providers.http.handlers import provider_routing


@pytest.mark.parametrize(
    ("role", "expected"), [(None, 401), ("member", 403), ("admin", 200)]
)
def test_laya_probe_requires_admin_and_handles_missing_configuration(
    role: str | None, expected: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VECTORA_AUTH_REQUIRED", "true")
    monkeypatch.setattr(provider_routing.settings, "systemone_laya_base_url", "")
    app = FastAPI()

    @app.middleware("http")
    async def identity(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if role:
            request.state.user = SimpleNamespace(role=role)
        return await call_next(request)

    app.include_router(provider_routing.router)
    response = TestClient(app).post("/provider-routing/decision-models/laya/test")
    assert response.status_code == expected
    if expected == 200:
        assert response.json() == {"status": "unconfigured"}
