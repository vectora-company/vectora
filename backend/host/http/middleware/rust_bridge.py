"""Protege o transporte TCP privado entre o host Rust e o backend Python."""

import hmac

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send


class RustBridgeMiddleware:
    def __init__(self, app: ASGIApp, token: str) -> None:
        if len(token) < 32:
            raise ValueError("Token da ponte Rust inválido")
        self.app = app
        self.token = token.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in ("http", "websocket"):
            supplied = next(
                (
                    value
                    for key, value in scope["headers"]
                    if key == b"x-vectora-rust-bridge"
                ),
                b"",
            )
            if not hmac.compare_digest(supplied, self.token):
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                else:
                    await JSONResponse(
                        {"detail": "Ponte não autorizada"}, status_code=403
                    )(scope, receive, send)
                return
        await self.app(scope, receive, send)
