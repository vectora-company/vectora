"""Trilha JSONL correlacionada de interface e tráfego da aplicação."""

from __future__ import annotations

import json
import logging
import os
import re
import secrets
import threading
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from starlette.types import ASGIApp, Message, Receive, Scope, Send

from backend.core.types.contracts import JsonObject, JsonValue

if TYPE_CHECKING:
    from backend.chat.http.handlers.autopsy import AutopsyClientEvent

logger = logging.getLogger(__name__)
_write_key = secrets.token_urlsafe(32)
_write_lock = threading.Lock()
_VOLATILE_PATH_SEGMENT = re.compile(
    r"^(?:[0-9a-f]{8}-[0-9a-f-]{27,}|[A-Za-z0-9_-]{40,}|[^/@\s]+@[^/@\s]+)$",
    re.IGNORECASE,
)


def enabled() -> bool:
    """Usa o mesmo opt-in explícito do raio-X existente."""
    return os.getenv("VECTORA_AGENT_AUDIT", "").lower() in {"1", "true", "yes", "on"}


def log_path() -> Path:
    home = Path(os.getenv("VECTORA_HOME", str(Path.home() / ".vectora")))
    return home / "logs" / "autopsy.jsonl"


def client_write_key() -> str:
    return _write_key


def safe_path(value: str) -> str:
    """Remove queries, fragments and volatile identifiers from recorded paths."""
    path = value.split("?", 1)[0].split("#", 1)[0]
    return "/".join(
        "{id}" if _VOLATILE_PATH_SEGMENT.fullmatch(part) else part
        for part in path.split("/")
    )[:256]


def _safe_path(scope: Scope) -> str:
    route = scope.get("route")
    route_path = getattr(route, "path", None)
    if isinstance(route_path, str):
        return route_path[:256]
    raw_path = scope.get("path", "")
    path = raw_path if isinstance(raw_path, str) else ""
    return safe_path(path)


def _byte_length(value: str | bytes) -> int:
    return len(value.encode("utf-8")) if isinstance(value, str) else len(value)


def record(event: str, **fields: JsonValue) -> None:
    """Acrescenta um evento de metadados; falhas de log não alteram a operação."""
    if not enabled():
        return
    payload: JsonObject = {
        "schema_version": 1,
        "event_id": str(uuid4()),
        "timestamp": datetime.now(UTC).isoformat(),
        "source": "backend",
        "event": event,
        **fields,
    }
    try:
        path = log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"
        with _write_lock, path.open("a", encoding="utf-8") as stream:
            stream.write(line)
    except OSError:
        logger.exception("autopsy_write_failed")


def record_frontend(event: AutopsyClientEvent) -> None:
    """Grava campos tipados enviados pelo renderer, sem conteúdo de tela."""
    record(
        event.event,
        source="frontend",
        client_event_id=event.event_id,
        client_timestamp=event.timestamp.isoformat(),
        route=safe_path(event.route),
        components=[
            component.model_dump(exclude_none=True) for component in event.components
        ],
        x=event.x,
        y=event.y,
        page_x=event.page_x,
        page_y=event.page_y,
        screen_x=event.screen_x,
        screen_y=event.screen_y,
        device_pixel_ratio=event.device_pixel_ratio,
        request_id=event.request_id,
        interaction_id=event.interaction_id,
        method=event.method,
        endpoint=safe_path(event.endpoint) if event.endpoint else None,
        status=event.status,
        close_code=event.close_code,
        duration_ms=event.duration_ms,
        byte_count=event.byte_count,
        error_type=event.error_type,
        transport=event.transport,
        state=event.state,
    )


class AutopsyMiddleware:
    """Registra metadados de requests, respostas em streaming e frames WS."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not enabled() or scope.get("type") not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return
        if scope.get("type") == "http":
            await self._http(scope, receive, send)
            return
        await self._websocket(scope, receive, send)

    async def _http(self, scope: Scope, receive: Receive, send: Send) -> None:
        started = time.perf_counter()
        state = scope.setdefault("state", {})
        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        request_id = state.get("request_id") or headers.get(
            b"x-request-id", b""
        ).decode("ascii", "ignore")
        correlation_id = state.get("correlation_id") or headers.get(
            b"x-correlation-id", b""
        ).decode("ascii", "ignore")
        interaction_id = headers.get(b"x-vectora-interaction-id", b"").decode(
            "ascii", "ignore"
        )
        content_length = headers.get(b"content-length", b"").decode("ascii", "ignore")
        request_bytes = int(content_length) if content_length.isdigit() else None
        method = scope.get("method", "")
        record(
            "backend.http.request.start",
            request_id=request_id,
            correlation_id=correlation_id,
            interaction_id=interaction_id,
            method=method,
            endpoint=_safe_path(scope),
            request_bytes=request_bytes,
        )
        status: int | None = None
        content_type = ""
        response_bytes = 0
        response_chunks = 0

        async def send_traced(message: Message) -> None:
            nonlocal status, content_type, response_bytes, response_chunks
            if message.get("type") == "http.response.start":
                status = int(message.get("status", 0))
                response_headers = {
                    key.lower(): value for key, value in message.get("headers", [])
                }
                content_type = response_headers.get(b"content-type", b"").decode(
                    "latin-1", "replace"
                )[:100]
                record(
                    "backend.http.response.start",
                    request_id=request_id,
                    correlation_id=correlation_id,
                    interaction_id=interaction_id,
                    endpoint=_safe_path(scope),
                    status=status,
                    content_type=content_type,
                    streaming="text/event-stream" in content_type,
                    request_bytes=request_bytes,
                )
            elif message.get("type") == "http.response.body":
                body = message.get("body", b"")
                chunk_bytes = len(body) if isinstance(body, bytes) else 0
                if chunk_bytes:
                    response_chunks += 1
                    response_bytes += chunk_bytes
                    record(
                        "backend.http.response.chunk",
                        request_id=request_id,
                        correlation_id=correlation_id,
                        interaction_id=interaction_id,
                        endpoint=_safe_path(scope),
                        chunk_index=response_chunks,
                        byte_count=chunk_bytes,
                        response_bytes=response_bytes,
                        elapsed_ms=round((time.perf_counter() - started) * 1000, 3),
                    )
                if not message.get("more_body", False):
                    record(
                        "backend.http.response.complete",
                        request_id=request_id,
                        correlation_id=correlation_id,
                        interaction_id=interaction_id,
                        endpoint=_safe_path(scope),
                        status=status,
                        content_type=content_type,
                        response_bytes=response_bytes,
                        response_chunks=response_chunks,
                        duration_ms=round((time.perf_counter() - started) * 1000, 3),
                    )
            await send(message)

        try:
            await self.app(scope, receive, send_traced)
        except BaseException as exc:
            # Cancellation remains cancellation; record only its event class.
            record(
                "backend.http.request.interrupted",
                request_id=request_id,
                correlation_id=correlation_id,
                interaction_id=interaction_id,
                endpoint=_safe_path(scope),
                error_type=type(exc).__name__,
                duration_ms=round((time.perf_counter() - started) * 1000, 3),
            )
            raise

    async def _websocket(self, scope: Scope, receive: Receive, send: Send) -> None:
        started = time.perf_counter()
        endpoint = _safe_path(scope)
        inbound = 0
        outbound = 0
        inbound_bytes = 0
        outbound_bytes = 0
        record("backend.websocket.connect", endpoint=endpoint)

        async def receive_traced() -> Message:
            nonlocal inbound, inbound_bytes
            message = await receive()
            kind = message.get("type")
            if kind == "websocket.receive":
                inbound += 1
                data = message.get("text") or message.get("bytes") or b""
                inbound_bytes += (
                    _byte_length(data) if isinstance(data, (str, bytes)) else 0
                )
            return message

        async def send_traced(message: Message) -> None:
            nonlocal outbound, outbound_bytes
            kind = message.get("type")
            if kind == "websocket.send":
                outbound += 1
                data = message.get("text") or message.get("bytes") or b""
                outbound_bytes += (
                    _byte_length(data) if isinstance(data, (str, bytes)) else 0
                )
            await send(message)
            if kind == "websocket.close":
                record(
                    "backend.websocket.close",
                    endpoint=endpoint,
                    close_code=message.get("code"),
                    inbound_messages=inbound,
                    inbound_bytes=inbound_bytes,
                    outbound_messages=outbound,
                    outbound_bytes=outbound_bytes,
                    duration_ms=round((time.perf_counter() - started) * 1000, 3),
                )

        try:
            await self.app(scope, receive_traced, send_traced)
        finally:
            # Some ASGI servers surface a disconnect without an application close.
            record(
                "backend.websocket.disconnected",
                endpoint=endpoint,
                inbound_messages=inbound,
                inbound_bytes=inbound_bytes,
                outbound_messages=outbound,
                outbound_bytes=outbound_bytes,
                duration_ms=round((time.perf_counter() - started) * 1000, 3),
            )
