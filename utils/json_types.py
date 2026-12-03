"""Formato de um valor JSON, compartilhado pelos scripts de ``utils/``."""

from __future__ import annotations

type JsonValue = (
    str | int | float | bool | list[JsonValue] | dict[str, JsonValue] | None
)
type JsonObject = dict[str, JsonValue]
