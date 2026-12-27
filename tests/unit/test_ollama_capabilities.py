"""Capacidades por modelo (`/api/show`) e embeddings (`/api/embed`) do Ollama.

Até aqui a capacidade do Ollama era resolvida por "o usuário configurou
`ollama_image_model`?" — configuração, não detecção. O `/api/show` devolve o
array ``capabilities`` (`vision`, `thinking`, `tools`, `embedding`) e o
`context_length`: é a fonte de verdade, e o Hermes usa exatamente esse
endpoint (`agent/model_metadata.py:1630,1688`).

Falha **fechada** é o invariante crítico: servidor fora do ar não pode
resultar em "tudo suportado", senão a UI oferece o que vai falhar depois.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import NoReturn

import httpx
import pytest
from httpx import Request, Response

from backend.providers.ollama.capabilities import (
    ModelCapabilities,
    clear_capabilities_cache,
    fetch_model_capabilities,
)
from backend.providers.ollama.client import OllamaClient, OllamaResponseError


def _client(handler: Callable[[httpx.Request], httpx.Response]) -> OllamaClient:
    return OllamaClient(
        base_url="http://127.0.0.1:11434",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )


@pytest.fixture(autouse=True)
def _limpa_cache() -> Iterator[None]:
    clear_capabilities_cache()
    yield
    clear_capabilities_cache()


class TestApiShow:
    @pytest.mark.asyncio
    async def test_capabilities_do_modelo_sao_lidas(self) -> None:
        def handler(_req: Request) -> Response:
            return httpx.Response(
                200,
                json={
                    "capabilities": ["completion", "tools", "vision", "thinking"],
                    "model_info": {"llama.context_length": 128000},
                },
            )

        caps = await fetch_model_capabilities(_client(handler), "llava:13b")

        assert caps.vision is True
        assert caps.thinking is True
        assert caps.tools is True
        assert caps.embedding is False
        assert caps.context_length == 128000

    @pytest.mark.asyncio
    async def test_modelo_de_embedding_e_reconhecido(self) -> None:
        def handler(_req: Request) -> Response:
            return httpx.Response(200, json={"capabilities": ["embedding"]})

        caps = await fetch_model_capabilities(_client(handler), "nomic-embed-text")

        assert caps.embedding is True
        assert caps.vision is False

    @pytest.mark.asyncio
    async def test_servidor_antigo_sem_capabilities_cai_no_fallback(self) -> None:
        """Erro/borda: servidor anterior ao campo `capabilities` — o Hermes
        usa o mesmo fallback (`model_info.*.vision.block_count`)."""

        def handler(_req: Request) -> Response:
            return httpx.Response(
                200,
                json={
                    "model_info": {
                        "clip.vision.block_count": 32,
                        "llama.context_length": 4096,
                    }
                },
            )

        caps = await fetch_model_capabilities(_client(handler), "llava-antigo")

        assert caps.vision is True
        assert caps.context_length == 4096

    @pytest.mark.asyncio
    async def test_servidor_fora_do_ar_falha_fechado(self) -> None:
        """Erro/borda crítico: sem resposta, **nenhuma** capacidade é
        assumida. Falhar aberto faria a UI oferecer o que vai quebrar."""

        def handler(_req: Request) -> NoReturn:
            raise httpx.ConnectError("connection refused")

        caps = await fetch_model_capabilities(_client(handler), "qualquer")

        assert caps == ModelCapabilities()
        assert not any((caps.vision, caps.thinking, caps.tools, caps.embedding))

    @pytest.mark.asyncio
    async def test_resultado_e_cacheado_por_modelo(self) -> None:
        chamadas = 0

        def handler(_req: Request) -> Response:
            nonlocal chamadas
            chamadas += 1
            return httpx.Response(200, json={"capabilities": ["vision"]})

        client = _client(handler)
        await fetch_model_capabilities(client, "llava:13b")
        await fetch_model_capabilities(client, "llava:13b")

        assert chamadas == 1, "consultou /api/show duas vezes pro mesmo modelo"

    @pytest.mark.asyncio
    async def test_modelos_diferentes_nao_compartilham_cache(self) -> None:
        """Erro/borda: cache por servidor em vez de por modelo daria a
        capacidade de um modelo a outro."""
        vistos: list[str] = []

        def handler(req: httpx.Request) -> httpx.Response:
            import json as _json

            vistos.append(_json.loads(req.content)["model"])
            return httpx.Response(200, json={"capabilities": ["vision"]})

        client = _client(handler)
        await fetch_model_capabilities(client, "modelo-a")
        await fetch_model_capabilities(client, "modelo-b")

        assert vistos == ["modelo-a", "modelo-b"]


class TestFactoryUsaEngine:
    def test_build_ollama_embeddings_anota_provider_e_modelo(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from backend.settings import settings as _s
        from backend.storage import factory

        monkeypatch.setattr(_s, "ollama_base_url", "http://127.0.0.1:11434")
        monkeypatch.setattr(_s, "ollama_embedding_model", "nomic-embed-text")

        emb = factory._build_ollama_embeddings()

        assert emb is not None
        assert emb.vectora_provider == "ollama"
        assert emb.vectora_model == "nomic-embed-text"
        from backend.engine_binding.llm import EngineEmbeddings

        assert isinstance(emb.inner, EngineEmbeddings)
        assert emb.inner.settings.protocol == "ollama"
        assert emb.inner.settings.base_url == "http://127.0.0.1:11434"

    def test_sem_modelo_configurado_devolve_none(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from backend.settings import settings as _s
        from backend.storage import factory

        monkeypatch.setattr(_s, "ollama_embedding_model", None)

        assert factory._build_ollama_embeddings() is None
