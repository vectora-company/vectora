"""``backend/llm/openrouter/client.py`` — cliente HTTP nativo do OpenRouter.

Fundação das 7 capacidades (chat, embeddings, rerank, imagem, TTS, STT,
vídeo). O tratamento de erro mora aqui uma vez só: cada capacidade herda o
mapeamento status → exceção tipada em vez de repetir.
"""

from __future__ import annotations

from builtins import type
from collections.abc import AsyncIterator, Callable

import httpx
import pytest

from backend.providers.openrouter.client import (
    OpenRouterAuthError,
    OpenRouterClient,
    OpenRouterCreditError,
    OpenRouterRateLimitError,
    OpenRouterResponseError,
    OpenRouterServerError,
)
from tests.json_values import dig


def _client(handler: Callable[[httpx.Request], httpx.Response]) -> OpenRouterClient:
    """Client apontando pra um transporte mockado — nada sai pra rede."""
    transport = httpx.MockTransport(handler)
    return OpenRouterClient(
        api_key="sk-or-test",
        http_client=httpx.AsyncClient(transport=transport),
    )


def test_safe_endpoint_redacts_credentials_path_and_query() -> None:
    assert (
        OpenRouterClient._safe_endpoint(
            "https://user:secret@omnirouter.example:8443/v1/api?token=hidden"
        )
        == "https://omnirouter.example:8443"
    )


class TestAuthEHeaders:
    @pytest.mark.asyncio
    async def test_manda_bearer_e_headers_de_atribuicao(self) -> None:
        capturado: dict[str, str] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            capturado.update(request.headers)
            return httpx.Response(200, json={"ok": True})

        async with _client(handler) as c:
            await c.post_json("/chat/completions", {"model": "x"})

        assert capturado["authorization"] == "Bearer sk-or-test"
        # OpenRouter usa estes dois pra atribuir o tráfego ao app na listagem
        # pública — sem eles o uso aparece como anônimo.
        assert capturado["http-referer"]
        assert capturado["x-title"]

    def test_sem_api_key_levanta_antes_de_qualquer_request(self) -> None:
        """Erro/borda: key vazia tem que falhar na construção. Deixar passar
        rende um 401 confuso lá na frente, longe da causa."""
        with pytest.raises(OpenRouterAuthError, match="OPENROUTER_API_KEY"):
            OpenRouterClient(api_key="")

    @pytest.mark.asyncio
    async def test_chave_opcional_omite_autorizacao_e_atribuicao(self) -> None:
        capturado: dict[str, str] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            capturado.update(request.headers)
            return httpx.Response(200, json={"ok": True})

        client = OpenRouterClient(
            api_key="",
            base_url="http://127.0.0.1:8080/v1",
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
            require_api_key=False,
            include_attribution=False,
        )
        async with client:
            await client.post_json("/chat/completions", {"model": "x"})

        assert "authorization" not in capturado
        assert "http-referer" not in capturado
        assert "x-title" not in capturado


class TestMapeamentoDeErro:
    @pytest.mark.parametrize(
        ("status", "excecao"),
        [
            (401, OpenRouterAuthError),
            (402, OpenRouterCreditError),
            (429, OpenRouterRateLimitError),
            (500, OpenRouterServerError),
            (503, OpenRouterServerError),
        ],
    )
    @pytest.mark.asyncio
    async def test_status_vira_excecao_tipada(
        self, status: int, excecao: type[Exception]
    ) -> None:
        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(status, json={"error": {"message": "falhou"}})

        async with _client(handler) as c:
            with pytest.raises(excecao):
                await c.post_json("/chat/completions", {"model": "x"})

    @pytest.mark.asyncio
    async def test_corpo_nao_json_vira_erro_tipado_e_nao_json_decode_error(
        self,
    ) -> None:
        """Erro/borda: proxy/CDN no meio devolve HTML numa falha. Sem este
        tratamento o `.json()` estoura com JSONDecodeError cru, que não diz
        nada ao usuário sobre o que aconteceu."""

        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, text="<html>gateway timeout</html>")

        async with _client(handler) as c:
            with pytest.raises(OpenRouterResponseError):
                await c.post_json("/chat/completions", {"model": "x"})

    @pytest.mark.asyncio
    async def test_mensagem_do_erro_do_provider_chega_na_excecao(self) -> None:
        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                402, json={"error": {"message": "Insufficient credits"}}
            )

        async with _client(handler) as c:
            with pytest.raises(OpenRouterCreditError, match="Insufficient credits"):
                await c.post_json("/chat/completions", {"model": "x"})
