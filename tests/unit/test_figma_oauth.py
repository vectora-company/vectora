"""Consulta Figma com a conta OAuth conectada."""

from unittest.mock import AsyncMock

import httpx
import pytest

from backend.integrations.figma.tools import figma


@pytest.mark.asyncio
async def test_arquivo_faz_consulta_com_token_individual(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token = AsyncMock(return_value=("private", True))
    monkeypatch.setattr(figma, "integration_token", token)

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.figma.com"
        assert request.url.path == "/v1/files/abc123"
        assert request.url.params["depth"] == "5"
        assert request.headers["Authorization"] == "Bearer private"
        return httpx.Response(200, json={"name": "Tela"})

    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: client(transport=httpx.MockTransport(respond), **kw),
    )
    assert "Tela" in await figma.figma_read_file("abc123", depth=10)
    token.assert_awaited_once_with(None, "figma", "FIGMA_ACCESS_TOKEN", "FIGMA_API_KEY")


@pytest.mark.asyncio
async def test_rejeita_chave_invalida_e_conta_desconectada(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert "inválida" in await figma.figma_read_file("../users")
    monkeypatch.setattr(figma, "integration_token", AsyncMock(return_value=("", False)))
    assert "Conecte" in await figma.figma_read_file("abc123")
