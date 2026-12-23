"""Consulta servidores do usuário conectado ao Discord por OAuth."""

from __future__ import annotations

import json

import httpx

from backend.auth.oauth.oauth_credentials import integration_token
from backend.tools.context import ToolContext
from backend.tools.registry import ToolExtras, vtool


@vtool(extras=ToolExtras(destructive=False, category="integrations", icon="list"))
async def discord_list_guilds(limit: int = 50, ctx: ToolContext | None = None) -> str:
    """Lista servidores Discord da conta conectada.

    Args:
        limit: Número máximo de servidores, até 200.
    """
    token, _ = await integration_token(
        ctx, "discord", "DISCORD_OAUTH_TOKEN", "DISCORD_USER_TOKEN"
    )
    if not token:
        return "Conecte sua conta Discord em Integrações."
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
            response = await client.get(
                "https://discord.com/api/v10/users/@me/guilds",
                params={"limit": max(1, min(limit, 200))},
                headers={"Authorization": f"Bearer {token}"},
            )
        if response.status_code != 200:
            return f"Discord retornou HTTP {response.status_code}."
        return json.dumps(response.json(), ensure_ascii=False)
    except (httpx.HTTPError, ValueError):
        return "Não foi possível consultar o Discord."
