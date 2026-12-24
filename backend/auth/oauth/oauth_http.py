"""Consultas HTTP autenticadas com credenciais OAuth por usuário."""

from __future__ import annotations

import json

import httpx

from backend.auth.oauth.oauth_credentials import integration_token
from backend.tools.context import ToolContext


async def oauth_json_get(
    provider: str, url: str, params: dict[str, str], ctx: ToolContext | None
) -> str:
    variable = provider.upper().replace("-", "_") + "_ACCESS_TOKEN"
    try:
        token, _ = await integration_token(ctx, provider, variable, variable)
        if not token:
            return f"Conecte {provider} em Integrações."
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            response = await client.get(
                url, params=params, headers={"Authorization": f"Bearer {token}"}
            )
        if response.status_code != 200:
            return f"{provider} retornou HTTP {response.status_code}."
        result = json.dumps(response.json(), ensure_ascii=False)
        return result[:50000] + (
            "\n[Resposta limitada a 50.000 caracteres.]" if len(result) > 50000 else ""
        )
    except (httpx.HTTPError, ValueError, RuntimeError):
        return f"Não foi possível consultar {provider}. Verifique a conexão OAuth."
