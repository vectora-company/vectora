"""Shared structural types used at native engine/API boundaries.

These aliases keep JSON payloads, tool approval options and usage counters
consistent without coupling the native engine to Pydantic serialization.
"""

from __future__ import annotations

from typing import NotRequired, TypedDict

type JsonScalar = str | int | float | bool | None
type JsonValue = JsonScalar | list[JsonValue] | dict[str, JsonValue]
type JsonObject = dict[str, JsonValue]


class ToolOption(TypedDict):
    """A single user-selectable option in a structured tool approval."""

    label: str
    value: str


class UsageSnapshot(TypedDict, total=False):
    """Provider usage counters emitted during one streamed turn."""

    input_tokens: int
    output_tokens: int
    total_tokens: int
    cached_input_tokens: int
    cache_write_tokens: int
    cost_usd: float


class ChangedFile(TypedDict, total=False):
    """Minimal file change envelope used by the review workbench."""

    path: str
    additions: int
    deletions: int
    patch: str


class ApprovalMetadata(TypedDict, total=False):
    """Redacted metadata persisted for a pending approval."""

    operation: str
    provider: str
    model: str
    estimate_version: str
    billable_unit: str
    currency: str
    estimated_units: int
    idempotency_key: str
    balance_after_reservation: int
    source: NotRequired[str]


def as_int(value: JsonValue) -> int:
    """Converte um escalar JSON como ``int()``; outros formatos são recusados."""
    if isinstance(value, int | float | str):
        return int(value)
    msg = f"valor sem conversão para inteiro: {value!r}"
    raise TypeError(msg)


def object_or_empty(value: JsonValue) -> JsonObject:
    """O valor como objeto JSON; vazio para qualquer outro formato."""
    return value if isinstance(value, dict) else {}


def objects_in(value: JsonValue) -> list[JsonObject]:
    """Os objetos de uma lista JSON; ignora o que não for objeto."""
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict)]


def text_or_empty(value: JsonValue) -> str:
    """O valor como texto; vazio para qualquer outro formato."""
    return value if isinstance(value, str) else ""


def int_or_zero(value: JsonValue) -> int:
    """O valor numérico como inteiro; zero quando não for um número."""
    if isinstance(value, int | float):
        return int(value)
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        return int(value)
    return 0


def float_vector(value: JsonValue) -> list[float] | None:
    """O valor como vetor numérico; ``None`` se algum item não for número."""
    if not isinstance(value, list):
        return None
    vector: list[float] = []
    for item in value:
        if isinstance(item, bool) or not isinstance(item, int | float):
            return None
        vector.append(float(item))
    return vector


def text_list(value: JsonValue) -> list[str]:
    """Os textos de uma lista JSON; ignora o que não for texto."""
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]
