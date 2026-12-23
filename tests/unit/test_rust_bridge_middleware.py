"""A ponte privada rejeita acesso direto ao servidor Python."""

import pytest
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.host.http.middleware.rust_bridge import RustBridgeMiddleware


def test_bridge_requires_token_for_http_and_websocket() -> None:
    app = FastAPI()
    token = "a" * 32
    app.add_middleware(RustBridgeMiddleware, token=token)

    @app.get("/health")
    def health() -> dict[str, bool]:
        return {"ok": True}

    @app.websocket("/socket")
    async def socket(websocket: WebSocket) -> None:
        await websocket.accept()
        await websocket.close()

    with TestClient(app) as client:
        assert client.get("/health").status_code == 403
        assert (
            client.get("/health", headers={"x-vectora-rust-bridge": token}).status_code
            == 200
        )
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/socket"):
                pass
        with client.websocket_connect(
            "/socket", headers={"x-vectora-rust-bridge": token}
        ):
            pass


def test_bridge_rejects_empty_configuration() -> None:
    with pytest.raises(ValueError):
        RustBridgeMiddleware(FastAPI(), "")
