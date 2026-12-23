from __future__ import annotations

import asyncio
import socket
from pathlib import Path

import pytest
from starlette.types import Message, Receive, Scope, Send

from backend.workbenches.terminal.desktop_terminal_bridge import (
    DesktopTerminalWebSocketGate,
    create_desktop_sockets,
)


def test_desktop_sockets_bind_uds_and_loopback_only(tmp_path: Path) -> None:
    path = tmp_path / "vectora.sock"
    sockets = create_desktop_sockets(path, 0)
    try:
        assert sockets[0].family == socket.AF_UNIX
        assert sockets[1].getsockname()[0] == "127.0.0.1"
        assert path.stat().st_mode & 0o777 == 0o600
    finally:
        for listener in sockets:
            listener.close()
        path.unlink(missing_ok=True)


@pytest.mark.parametrize(
    ("scope", "expected"),
    [
        (
            {
                "type": "websocket",
                "path": "/vectora.terminal.v1/ws",
                "server": ("127.0.0.1", 8765),
            },
            "app",
        ),
        (
            {"type": "websocket", "path": "/health", "server": ("127.0.0.1", 8765)},
            "close",
        ),
        ({"type": "http", "path": "/health", "server": ("127.0.0.1", 8765)}, "404"),
        ({"type": "http", "path": "/health", "server": None}, "app"),
    ],
)
def test_loopback_gate_exposes_only_terminal_websocket(
    scope: Scope, expected: str
) -> None:
    calls: list[str] = []

    async def app(
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        del scope, receive, send
        calls.append("app")

    async def send(message: Message) -> None:
        calls.append("close" if message["type"] == "websocket.close" else "404")

    async def receive() -> Message:
        return {"type": "websocket.connect"}

    asyncio.run(DesktopTerminalWebSocketGate(app, 8765)(scope, receive, send))
    assert expected in calls
