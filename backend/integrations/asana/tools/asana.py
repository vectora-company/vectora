"""Consulta de projetos e tarefas no Asana pela conta conectada."""

from __future__ import annotations

import json
import re

import httpx

from backend.auth.oauth.oauth_credentials import integration_token
from backend.tools.context import ToolContext
from backend.tools.registry import ToolExtras, vtool

_API = "https://app.asana.com/api/1.0"


async def _get(path: str, params: dict[str, str], ctx: ToolContext | None) -> str:
    token, _ = await integration_token(
        ctx, "asana", "ASANA_OAUTH_TOKEN", "ASANA_API_KEY"
    )
    if not token:
        return "Conecte sua conta Asana em Integrações."
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
            response = await client.get(
                _API + path,
                params=params,
                headers={"Authorization": f"Bearer {token}"},
            )
        if response.status_code != 200:
            return f"Asana retornou HTTP {response.status_code}."
        return json.dumps(response.json().get("data"), ensure_ascii=False)
    except (httpx.HTTPError, ValueError):
        return "Não foi possível consultar o Asana."


@vtool(extras=ToolExtras(destructive=False, category="integrations", icon="list"))
async def asana_list_projects(
    workspace_id: str, limit: int = 20, ctx: ToolContext | None = None
) -> str:
    """Lista projetos de um workspace Asana.

    Args:
        workspace_id: Identificador do workspace.
        limit: Número máximo de projetos, até 100.
    """
    if not re.fullmatch(r"[0-9]+", workspace_id):
        return "Identificador de workspace inválido."
    return await _get(
        "/projects",
        {
            "workspace": workspace_id,
            "limit": str(max(1, min(limit, 100))),
            "opt_fields": "gid,name,archived,permalink_url",
        },
        ctx,
    )


@vtool(extras=ToolExtras(destructive=False, category="integrations", icon="list"))
async def asana_list_tasks(
    project_id: str, limit: int = 20, ctx: ToolContext | None = None
) -> str:
    """Lista tarefas de um projeto Asana.

    Args:
        project_id: Identificador do projeto.
        limit: Número máximo de tarefas, até 100.
    """
    if not re.fullmatch(r"[0-9]+", project_id):
        return "Identificador de projeto inválido."
    return await _get(
        f"/projects/{project_id}/tasks",
        {
            "limit": str(max(1, min(limit, 100))),
            "opt_fields": "gid,name,completed,due_on,assignee.name,permalink_url",
        },
        ctx,
    )
