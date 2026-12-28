"""Consultas Discord usam o token OAuth individual."""

from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock

import httpx
import pytest

from backend.integrations.discord.tools import discord
from backend.tools.context import ToolContext


@pytest.mark.asyncio
async def test_lista_servidores_com_token_individual(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = cast("ToolContext", SimpleNamespace(user_id="alice"))
    token = AsyncMock(return_value=("private", True))
    monkeypatch.setattr(discord, "integration_token", token)

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v10/users/@me/guilds"
        assert request.url.params["limit"] == "200"
        assert request.headers["Authorization"] == "Bearer private"
        return httpx.Response(200, json=[{"id": "123", "name": "Comunidade"}])

    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: client(transport=httpx.MockTransport(respond), **kw),
    )
    assert "Comunidade" in await discord.discord_list_guilds(300, ctx)
    token.assert_awaited_once_with(
        ctx, "discord", "DISCORD_OAUTH_TOKEN", "DISCORD_USER_TOKEN"
    )


@pytest.mark.asyncio
async def test_lista_sem_conexao(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        discord, "integration_token", AsyncMock(return_value=("", False))
    )
    assert (
        await discord.discord_list_guilds()
        == "Conecte sua conta Discord em Integrações."
    )
