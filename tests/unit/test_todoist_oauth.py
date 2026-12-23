"""Consultas Todoist usam OAuth individual."""

from unittest.mock import AsyncMock

import httpx
import pytest

from backend.integrations.todoist.tools import todoist


@pytest.mark.asyncio
async def test_lista_tarefas_com_token_individual(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = AsyncMock(return_value=("private", True))
    monkeypatch.setattr(todoist, "integration_token", token)

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/v1/tasks"
        assert request.url.params["limit"] == "200"
        assert request.headers["Authorization"] == "Bearer private"
        return httpx.Response(200, json={"results": [{"content": "Tarefa"}]})

    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: client(transport=httpx.MockTransport(respond), **kw),
    )
    assert "Tarefa" in await todoist.todoist_list_tasks(300)
    token.assert_awaited_once_with(
        None, "todoist", "TODOIST_ACCESS_TOKEN", "TODOIST_API_KEY"
    )


@pytest.mark.asyncio
async def test_projetos_sem_conexao(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        todoist, "integration_token", AsyncMock(return_value=("", False))
    )
    assert (
        await todoist.todoist_list_projects()
        == "Conecte sua conta Todoist em Integrações."
    )
