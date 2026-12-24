"""Consultas de tarefas e projetos Todoist por conta conectada."""

from __future__ import annotations

import json

import httpx

from backend.auth.oauth.oauth_credentials import integration_token
from backend.tools.context import ToolContext
from backend.tools.registry import ToolExtras, vtool


async def _list(resource: str, limit: int, ctx: ToolContext | None) -> str:
    token, _ = await integration_token(
        ctx, "todoist", "TODOIST_ACCESS_TOKEN", "TODOIST_API_KEY"
    )
    if not token:
        return "Conecte sua conta Todoist em Integrações."
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
            response = await client.get(
                f"https://api.todoist.com/api/v1/{resource}",
                params={"limit": max(1, min(limit, 200))},
                headers={"Authorization": f"Bearer {token}"},
            )
        if response.status_code != 200:
            return f"Todoist retornou HTTP {response.status_code}."
        return json.dumps(response.json(), ensure_ascii=False)
    except (httpx.HTTPError, ValueError):
        return "Não foi possível consultar o Todoist."


@vtool(extras=ToolExtras(destructive=False, category="integrations", icon="list"))
async def todoist_list_tasks(limit: int = 50, ctx: ToolContext | None = None) -> str:
    """Lista tarefas ativas do Todoist.

    Args:
        limit: Número máximo de tarefas, até 200.
    """
    return await _list("tasks", limit, ctx)


@vtool(extras=ToolExtras(destructive=False, category="integrations", icon="list"))
async def todoist_list_projects(limit: int = 50, ctx: ToolContext | None = None) -> str:
    """Lista projetos do Todoist.

    Args:
        limit: Número máximo de projetos, até 200.
    """
    return await _list("projects", limit, ctx)
