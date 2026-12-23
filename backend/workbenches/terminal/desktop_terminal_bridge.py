"""Loopback-only WebSocket bridge for the Electron desktop terminal."""

from __future__ import annotations

import socket
import stat
from pathlib import Path

from starlette.types import ASGIApp, Receive, Scope, Send

TERMINAL_WS_PATH = "/vectora.terminal.v1/ws"


def create_desktop_sockets(uds_path: str | Path, port: int) -> list[socket.socket]:
    """Bind the private desktop API socket and terminal-only loopback socket."""
    uds = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    tcp: socket.socket | None = None
    try:
        uds.bind(str(uds_path))
        Path(uds_path).chmod(stat.S_IRUSR | stat.S_IWUSR)
        uds.listen(socket.SOMAXCONN)
        tcp = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        tcp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        tcp.bind(("127.0.0.1", port))
        tcp.listen(socket.SOMAXCONN)
        return [uds, tcp]
    except BaseException:
        uds.close()
        if tcp is not None:
            tcp.close()
        Path(uds_path).unlink(missing_ok=True)
        raise


class DesktopTerminalWebSocketGate:
    """Restrict the desktop's loopback TCP listener to the terminal WebSocket."""

    def __init__(self, app: ASGIApp, port: int) -> None:
        self.app = app
        self.port = port

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        server = scope.get("server")
        is_bridge = (
            isinstance(server, tuple)
            and server[0] == "127.0.0.1"
            and server[1] == self.port
        )
        if not is_bridge:
            await self.app(scope, receive, send)
            return
        if scope.get("type") == "websocket" and scope.get("path") == TERMINAL_WS_PATH:
            await self.app(scope, receive, send)
            return
        if scope.get("type") == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        await send(
            {
                "type": "http.response.start",
                "status": 404,
                "headers": [(b"content-length", b"0")],
            }
        )
        await send({"type": "http.response.body", "body": b""})
