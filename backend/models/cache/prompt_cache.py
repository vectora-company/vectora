"""Chave de cache de prompt da conversa corrente.

O loop publica o id da conversa aqui e os clients que aceitam uma chave de
roteamento de cache (OpenAI ``prompt_cache_key``) a repassam. Chamadas da
mesma conversa vão para o mesmo cache, o que aumenta a taxa de acerto do
prefixo estável.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from contextvars import ContextVar
from typing import TYPE_CHECKING, Literal, cast

from backend.core.types.contracts import JsonValue

if TYPE_CHECKING:
    from backend.tools.registry import ToolSpec

prompt_cache_key: ContextVar[str | None] = ContextVar("prompt_cache_key", default=None)


CacheStatus = Literal["unknown", "hit", "write", "miss"]


def classify_cache_status(usage: Mapping[str, int | float] | None) -> CacheStatus:
    """Classifica cache sem inferir hit quando o provider não o reporta."""
    if not usage:
        return "unknown"
    cached = usage.get("cached_input_tokens", 0)
    written = usage.get("cache_write_tokens", 0)
    if isinstance(cached, (int, float)) and cached > 0:
        return "hit"
    if isinstance(written, (int, float)) and written > 0:
        return "write"
    if "cached_input_tokens" in usage or "cache_write_tokens" in usage:
        return "miss"
    return "unknown"


def build_prompt_cache_key(
    thread_id: str,
    *,
    model: str | None = None,
    policy_version: str | None = None,
    tools: list[ToolSpec] | None = None,
) -> str:
    """Cria namespace estável para o prefixo estrutural da sessão.

    Mensagens não entram na chave. Modelo, policy e schemas de tools entram
    porque qualquer mudança neles pode invalidar o prefixo cacheado pelo
    provider. A chave não contém prompts, argumentos nem segredos.
    """
    tool_payload: list[JsonValue] = []
    for spec in tools or []:
        try:
            tool_payload.append(cast("JsonValue", dict(spec.openai_schema())))
        except Exception:
            tool_payload.append({"name": getattr(spec, "name", "")})
    tool_payload.sort(
        key=lambda value: json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            default=str,
        )
    )
    canonical = json.dumps(
        {
            "thread_id": thread_id,
            "model": model or "",
            "policy_version": policy_version or "",
            "tools": tool_payload,
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return f"vectora-context-v1:{hashlib.sha256(canonical).hexdigest()}"
