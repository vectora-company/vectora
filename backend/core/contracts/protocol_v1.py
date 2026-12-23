"""Generated from protocol/vectora/v1.schema.json. Do not edit."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Capability(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: str
    implemented: bool
    installed: bool | None
    configured: bool | None
    authorized: bool | None


class Capabilities(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    protocol_version: Literal["1"]
    backend: Literal["python", "rust"]
    capabilities: list[Capability]


class EngineContract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: str
    version: str


class EngineContracts(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    engine_version: str | None
    contracts: list[EngineContract]


class StreamCursor(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    seq: int = Field(ge=0)
    event_id: str


class ErrorDetail(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    code: str
    message: str
