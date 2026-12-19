"""Contratos das consultas Asana com OAuth por usuário."""

from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock

import httpx
import pytest

from backend.tools import asana
from backend.tools.context import ToolContext


@pytest.mark.asyncio
async def test_lista_projetos_com_token_do_usuario(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ctx = cast(ToolContext, SimpleNamespace(user_id="alice"))
    token = AsyncMock(return_value=("private", True))
    monkeypatch.setattr(asana, "integration_token", token)

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "app.asana.com"
        assert request.url.params["workspace"] == "123"
        assert request.url.params["limit"] == "100"
        assert request.headers["Authorization"] == "Bearer private"
        return httpx.Response(200, json={"data": [{"gid": "456", "name": "Projeto"}]})

    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: client(transport=httpx.MockTransport(respond), **kw),
    )
    assert '"name": "Projeto"' in await asana.asana_list_projects("123", 200, ctx)
    token.assert_awaited_once_with(ctx, "asana", "ASANA_OAUTH_TOKEN", "ASANA_API_KEY")


@pytest.mark.asyncio
async def test_tarefas_rejeita_id_invalido_sem_chamada(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = AsyncMock()
    monkeypatch.setattr(asana, "integration_token", token)
    assert (
        await asana.asana_list_tasks("../users") == "Identificador de projeto inválido."
    )
    token.assert_not_awaited()


@pytest.mark.asyncio
async def test_consulta_sem_token_nao_chama_api(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(asana, "integration_token", AsyncMock(return_value=("", False)))
    assert (
        await asana.asana_list_tasks("123") == "Conecte sua conta Asana em Integrações."
    )
