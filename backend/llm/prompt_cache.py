"""Chave de cache de prompt da conversa corrente.

O loop publica o id da conversa aqui e os clients que aceitam uma chave de
roteamento de cache (OpenAI ``prompt_cache_key``) a repassam. Chamadas da
mesma conversa vão para o mesmo cache, o que aumenta a taxa de acerto do
prefixo estável.
"""

from __future__ import annotations

import hashlib
import json
from contextvars import ContextVar
from typing import TYPE_CHECKING, cast

from backend.vtypes.contracts import JsonObject, JsonValue

if TYPE_CHECKING:
    from backend.tools.registry import ToolSpec

prompt_cache_key: ContextVar[str | None] = ContextVar("prompt_cache_key", default=None)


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
            tool_payload.append(cast(JsonValue, dict(spec.openai_schema())))
        except Exception:
            tool_payload.append({"name": getattr(spec, "name", "")})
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
