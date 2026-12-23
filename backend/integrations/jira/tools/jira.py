"""Tools do Jira para o agente.

Requer JIRA_API_TOKEN, JIRA_BASE_URL e JIRA_EMAIL no ambiente.
"""

from __future__ import annotations

import base64
import logging
import os
import re

from backend.auth.oauth.oauth_credentials import integration_token
from backend.tools.context import ToolContext
from backend.tools.registry import ToolExtras, vtool

logger = logging.getLogger(__name__)


async def _auth(ctx: ToolContext | None) -> tuple[str, dict[str, str]]:
    token, oauth = await integration_token(
        ctx, "jira", "JIRA_OAUTH_TOKEN", "JIRA_API_TOKEN"
    )
    values = dict(os.environ) if ctx is None else {}
    if ctx is not None:
        from backend.auth.rbac.auth import get_env_overrides

        values = await get_env_overrides(ctx.user_id)
        if bool(ctx._extra.get("allow_global_credentials")):
            values = {**os.environ, **values}
    email = values.get("JIRA_EMAIL", "")
    base_url = values.get("JIRA_BASE_URL", "").rstrip("/")
    if oauth:
        import httpx

        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
            response = await client.get(
                "https://api.atlassian.com/oauth/token/accessible-resources",
                headers=headers,
            )
        response.raise_for_status()
        resources = response.json()
        if not isinstance(resources, list):
            raise RuntimeError("Resposta inválida do Jira.")
        sites = [
            site
            for site in resources
            if isinstance(site, dict)
            and isinstance(site.get("id"), str)
            and re.fullmatch(r"[a-zA-Z0-9-]+", site["id"])
            and any("jira" in str(scope) for scope in site.get("scopes", []))
            and (not base_url or str(site.get("url", "")).rstrip("/") == base_url)
        ]
        if len(sites) != 1:
            raise RuntimeError(
                "Configure JIRA_BASE_URL para selecionar um site autorizado."
            )
        return f"https://api.atlassian.com/ex/jira/{sites[0]['id']}", headers
    if not token or not email or not base_url:
        raise RuntimeError(
            "JIRA_API_TOKEN, JIRA_EMAIL e JIRA_BASE_URL são obrigatórios. Configure em Integrações."
        )
    cred = base64.b64encode(f"{email}:{token}".encode()).decode()
    return base_url, {
        "Authorization": f"Basic {cred}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }


@vtool(extras=ToolExtras(destructive=False, category="integrations", icon="list"))
async def jira_list_issues(
    jql: str = "assignee = currentUser() ORDER BY updated DESC",
    max_results: int = 20,
    ctx: ToolContext | None = None,
) -> str:
    """Lista issues do Jira usando JQL.

    Args:
        jql: Query JQL (ex: 'project = PROJ AND status = "In Progress"').
        max_results: Número máximo de issues (padrão 20).
    """
    try:
        import httpx

        base_url, headers = await _auth(ctx)
        params = {
            "jql": jql,
            "maxResults": min(max_results, 50),
            "fields": "summary,status,assignee,priority,issuetype",
        }
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(
                f"{base_url}/rest/api/3/search", params=params, headers=headers
            )
        r.raise_for_status()
        issues = r.json().get("issues", [])
        if not issues:
            return "Nenhuma issue encontrada."
        lines = []
        for i in issues:
            fields = i.get("fields", {})
            status = fields.get("status", {}).get("name", "?")
            assignee_data = fields.get("assignee")
            assignee = assignee_data.get("displayName", "—") if assignee_data else "—"
            lines.append(
                f"[{i['key']}] {fields.get('summary', '')} — {status} — {assignee}"
            )
        return "\n".join(lines)
    except Exception as exc:
        logger.exception("jira_list_issues error")
        return f"Erro ao listar issues Jira: {exc}"


@vtool(extras=ToolExtras(destructive=True, category="integrations", icon="plus-circle"))
async def jira_create_issue(
    project_key: str,
    summary: str,
    description: str = "",
    issue_type: str = "Task",
    ctx: ToolContext | None = None,
) -> str:
    """Cria uma issue no Jira.

    Args:
        project_key: Chave do projeto (ex: 'PROJ').
        summary: Título da issue.
        description: Descrição em texto simples.
        issue_type: Tipo da issue (Task, Bug, Story, Epic).
    """
    try:
        import httpx

        base_url, headers = await _auth(ctx)
        body = {
            "fields": {
                "project": {"key": project_key},
                "summary": summary,
                "description": {
                    "type": "doc",
                    "version": 1,
                    "content": [
                        {
                            "type": "paragraph",
                            "content": [
                                {"type": "text", "text": description or summary}
                            ],
                        }
                    ],
                },
                "issuetype": {"name": issue_type},
            }
        }
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.post(
                f"{base_url}/rest/api/3/issue", json=body, headers=headers
            )
        r.raise_for_status()
        key = r.json().get("key", "?")
        return f"Issue criada: {key} — {summary}"
    except Exception as exc:
        logger.exception("jira_create_issue error project=%s", project_key)
        return f"Erro ao criar issue Jira: {exc}"


@vtool(extras=ToolExtras(destructive=True, category="integrations", icon="move"))
async def jira_transition(
    issue_key: str, transition_name: str, ctx: ToolContext | None = None
) -> str:
    """Muda o status de uma issue do Jira.

    Args:
        issue_key: Chave da issue (ex: 'PROJ-42').
        transition_name: Nome da transição (ex: 'In Progress', 'Done').
    """
    try:
        import httpx

        base_url, headers = await _auth(ctx)
        async with httpx.AsyncClient(timeout=10) as client:
            tr = await client.get(
                f"{base_url}/rest/api/3/issue/{issue_key}/transitions", headers=headers
            )
            tr.raise_for_status()
            transitions = tr.json().get("transitions", [])
            match = next(
                (
                    t
                    for t in transitions
                    if transition_name.lower() in t["name"].lower()
                ),
                None,
            )
            if not match:
                avail = ", ".join(t["name"] for t in transitions)
                return f"Transição '{transition_name}' não encontrada. Disponíveis: {avail}"

            r = await client.post(
                f"{base_url}/rest/api/3/issue/{issue_key}/transitions",
                json={"transition": {"id": match["id"]}},
                headers=headers,
            )
        if r.status_code in {200, 204}:
            return f"Issue {issue_key} movida para '{match['name']}'."
        return f"Erro ao transicionar: {r.status_code} — {r.text}"
    except Exception as exc:
        logger.exception("jira_transition error issue=%s", issue_key)
        return f"Erro ao transicionar issue Jira: {exc}"
