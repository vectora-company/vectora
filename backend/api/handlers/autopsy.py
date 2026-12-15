"""Recebe a trilha de interface e expõe o estado opt-in da autópsia."""

from __future__ import annotations

import hmac
import ipaddress
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from backend.services import autopsy

router = APIRouter(prefix="/debug/autopsy", tags=["autopsy"])


class AutopsyComponent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tag: str = Field(min_length=1, max_length=24)
    role: str | None = Field(default=None, max_length=48)
    component: str | None = Field(default=None, max_length=100)
    slot: str | None = Field(default=None, max_length=100)


class AutopsyClientEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(min_length=1, max_length=80)
    timestamp: datetime
    event: Literal[
        "frontend.ui.click",
        "frontend.ui.input",
        "frontend.route.change",
        "frontend.fetch.start",
        "frontend.fetch.response",
        "frontend.fetch.error",
        "frontend.transport",
        "frontend.runtime.error",
    ]
    route: str = Field(default="", max_length=256)
    components: list[AutopsyComponent] = Field(default_factory=list, max_length=8)
    x: float | None = Field(default=None, ge=-100_000, le=100_000)
    y: float | None = Field(default=None, ge=-100_000, le=100_000)
    page_x: float | None = Field(default=None, ge=-100_000, le=100_000)
    page_y: float | None = Field(default=None, ge=-100_000, le=100_000)
    screen_x: float | None = Field(default=None, ge=-100_000, le=100_000)
    screen_y: float | None = Field(default=None, ge=-100_000, le=100_000)
    device_pixel_ratio: float | None = Field(default=None, ge=0, le=16)
    request_id: str | None = Field(default=None, max_length=128)
    interaction_id: str | None = Field(default=None, max_length=80)
    method: str | None = Field(default=None, max_length=12)
    endpoint: str | None = Field(default=None, max_length=256)
    status: int | None = Field(default=None, ge=100, le=599)
    close_code: int | None = Field(default=None, ge=100, le=4999)
    duration_ms: float | None = Field(default=None, ge=0, le=86_400_000)
    byte_count: int | None = Field(default=None, ge=0, le=2**53)
    error_type: str | None = Field(default=None, max_length=100)
    transport: Literal["eventsource", "websocket"] | None = None
    state: Literal["open", "message", "error", "close", "send"] | None = None


class AutopsyBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    events: list[AutopsyClientEvent] = Field(min_length=1, max_length=64)


class AutopsyConfig(BaseModel):
    enabled: bool
    write_key: str = ""


def _may_read_key(request: Request) -> bool:
    client = request.client
    if client is not None:
        try:
            if ipaddress.ip_address(client.host).is_loopback:
                return True
        except ValueError:
            pass
    return getattr(request.state, "user", None) is not None


@router.get("/config", response_model=AutopsyConfig)
async def get_autopsy_config(request: Request) -> AutopsyConfig:
    if not autopsy.enabled():
        return AutopsyConfig(enabled=False)
    if not _may_read_key(request):
        raise HTTPException(
            status_code=401, detail="Autópsia requer uma sessão local autenticada."
        )
    return AutopsyConfig(enabled=True, write_key=autopsy.client_write_key())


@router.post(
    "/events",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {"schema": AutopsyBatch.model_json_schema()}
            },
        }
    },
    responses={
        403: {"description": "Chave de autópsia inválida."},
        413: {"description": "Lote de eventos excede o limite."},
    },
)
async def ingest_autopsy_events(
    request: Request,
    write_key: Annotated[str, Header(alias="X-Vectora-Autopsy-Key")],
) -> dict[str, int]:
    if not autopsy.enabled():
        raise HTTPException(status_code=404, detail="Autópsia desativada.")
    if not hmac.compare_digest(write_key, autopsy.client_write_key()):
        raise HTTPException(status_code=403, detail="Chave de autópsia inválida.")
    raw_body = bytearray()
    async for chunk in request.stream():
        raw_body.extend(chunk)
        if len(raw_body) > 128 * 1024:
            raise HTTPException(
                status_code=413, detail="Lote de autópsia excede o limite."
            )
    try:
        body = AutopsyBatch.model_validate_json(raw_body)
    except ValidationError as exc:
        raise HTTPException(
            status_code=422, detail="Lote de autópsia inválido."
        ) from exc
    for event in body.events:
        autopsy.record_frontend(event)
    return {"accepted": len(body.events)}
