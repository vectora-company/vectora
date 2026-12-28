"""Seleção de sites autorizados no Jira OAuth."""

from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock

import httpx
import pytest

from backend.integrations.jira.tools import jira
from backend.tools.context import ToolContext


@pytest.mark.asyncio
async def test_jira_oauth_seleciona_site_sem_enviar_token_ao_dominio_configurado(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend.auth.rbac import auth

    monkeypatch.setattr(
        jira, "integration_token", AsyncMock(return_value=("token", True))
    )
    monkeypatch.setattr(
        auth,
        "get_env_overrides",
        AsyncMock(return_value={"JIRA_BASE_URL": "https://site.atlassian.net"}),
    )
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json=[
                {
                    "id": "cloud-id",
                    "url": "https://site.atlassian.net",
                    "scopes": ["read:jira-work"],
                },
                {
                    "id": "other",
                    "url": "https://other.atlassian.net",
                    "scopes": ["read:jira-work"],
                },
            ],
        )
    )
    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: client(transport=transport, **kw)
    )
    ctx = cast("ToolContext", SimpleNamespace(user_id="alice", _extra={}))
    url, headers = await jira._auth(ctx)
    assert url == "https://api.atlassian.com/ex/jira/cloud-id"
    assert headers["Authorization"] == "Bearer token"


@pytest.mark.asyncio
async def test_jira_oauth_recusa_sites_ambiguos(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend.auth.rbac import auth

    monkeypatch.setattr(
        jira, "integration_token", AsyncMock(return_value=("token", True))
    )
    monkeypatch.setattr(auth, "get_env_overrides", AsyncMock(return_value={}))
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json=[
                {"id": "a", "scopes": ["read:jira-work"]},
                {"id": "b", "scopes": ["read:jira-work"]},
            ],
        )
    )
    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: client(transport=transport, **kw)
    )
    with pytest.raises(RuntimeError, match="JIRA_BASE_URL"):
        await jira._auth(
            cast("ToolContext", SimpleNamespace(user_id="alice", _extra={}))
        )
