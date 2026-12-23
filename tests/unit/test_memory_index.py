"""Tests — índice de busca unificado (memórias textuais + documentos RAG).

Verifica:
- busca combina fatos e documentos sem confundir buckets com conteúdo
- falha isolada num backend não derruba os resultados do outro
- filtro por `types` restringe a busca a um subconjunto
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock

import pytest

from backend.memory.memory_index import _search_facts, search_unified_memory
from backend.core.testing.mocks import NativeInMemoryStore
from backend.core.types.contracts import JsonObject


@pytest.fixture
def store() -> NativeInMemoryStore:
    return NativeInMemoryStore()


class TestSearchUnifiedMemoryHappyPath:
    """A busca inclui os dois formatos de conhecimento persistente."""

    async def test_returns_fact_and_rag_document(
        self, store: NativeInMemoryStore, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await store.aput(
            ("user", "user-1", "memories"),
            "godot-fact",
            {"content": "Godot usa GDScript por padrão", "metadata": {}},
        )
        monkeypatch.setattr(
            "backend.chat.agent_factory.get_store", AsyncMock(return_value=store)
        )
        monkeypatch.setattr(
            "backend.memory.tools.rag.vector_search",
            AsyncMock(
                return_value=json.dumps(
                    {
                        "results": [
                            {
                                "id": "doc-1",
                                "content": "Documentação oficial do Godot 4.7",
                                "collection": "godot-docs",
                                "metadata": {"source": "Manual do Godot"},
                                "score": 0.9,
                            }
                        ]
                    }
                )
            ),
        )

        hits = await search_unified_memory(
            "godot", user_id="user-1", workspace_id="ws-1"
        )

        types = {h.type for h in hits}
        assert types == {"fact", "document"}
        assert any(h.id == "godot-fact" for h in hits)
        assert any(h.id == "doc-1" for h in hits)


class TestSearchUnifiedMemoryEmptyUser:
    """Usuário sem nenhuma memória de nenhum tipo não lança, devolve []."""

    async def test_empty_user_returns_empty_list(
        self, store: NativeInMemoryStore, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "backend.chat.agent_factory.get_store", AsyncMock(return_value=store)
        )
        monkeypatch.setattr(
            "backend.memory.tools.rag.vector_search",
            AsyncMock(return_value=json.dumps({"results": []})),
        )

        hits = await search_unified_memory(
            "qualquer coisa", user_id="user-sem-nada", workspace_id="ws-1"
        )

        assert hits == []

    async def test_no_workspace_id_skips_bucket_search_without_raising(
        self, store: NativeInMemoryStore, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "backend.chat.agent_factory.get_store", AsyncMock(return_value=store)
        )
        vector_search = AsyncMock(return_value=json.dumps({"results": []}))
        monkeypatch.setattr("backend.memory.tools.rag.vector_search", vector_search)

        hits = await search_unified_memory(
            "qualquer coisa", user_id="user-1", workspace_id=None
        )

        assert hits == []
        vector_search.assert_not_awaited()


class TestSearchUnifiedMemoryIsolatesFailures:
    """Falhas no store textual e na busca RAG são independentes."""

    async def test_rag_failure_does_not_break_text_memories(
        self, store: NativeInMemoryStore, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await store.aput(
            ("user", "user-1", "memories"),
            "surviving-fact",
            {"content": "fato sobrevive à falha de skills", "metadata": {}},
        )
        monkeypatch.setattr(
            "backend.chat.agent_factory.get_store", AsyncMock(return_value=store)
        )

        monkeypatch.setattr(
            "backend.memory.tools.rag.vector_search",
            AsyncMock(side_effect=RuntimeError("índice RAG indisponível")),
        )

        hits = await search_unified_memory(
            "fato", user_id="user-1", workspace_id="ws-1"
        )

        types = {h.type for h in hits}
        assert "fact" in types
        assert "document" not in types

    async def test_broken_text_store_does_not_break_rag_documents(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "backend.chat.agent_factory.get_store",
            AsyncMock(side_effect=RuntimeError("store indisponível")),
        )
        monkeypatch.setattr(
            "backend.memory.tools.rag.vector_search",
            AsyncMock(
                return_value=json.dumps(
                    {
                        "results": [
                            {
                                "id": "doc-1",
                                "content": "documento disponível",
                                "collection": "docs",
                                "metadata": {},
                            }
                        ]
                    }
                )
            ),
        )

        hits = await search_unified_memory(
            "godot", user_id="user-1", workspace_id="ws-1"
        )

        types = {h.type for h in hits}
        assert "fact" not in types
        assert "document" in types


class TestSearchUnifiedMemoryTypesFilter:
    """`types` restringe a busca a um subconjunto explícito."""

    async def test_types_filter_skips_untargeted_storages(
        self, store: NativeInMemoryStore, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        await store.aput(
            ("user", "user-1", "memories"),
            "a-fact",
            {"content": "conteúdo", "metadata": {}},
        )
        monkeypatch.setattr(
            "backend.chat.agent_factory.get_store", AsyncMock(return_value=store)
        )
        vector_search = AsyncMock(return_value=json.dumps({"results": []}))
        monkeypatch.setattr("backend.memory.tools.rag.vector_search", vector_search)

        hits = await search_unified_memory(
            "conteúdo",
            user_id="user-1",
            workspace_id="ws-1",
            types=frozenset({"fact"}),
        )

        assert all(h.type == "fact" for h in hits)
        vector_search.assert_not_awaited()


class TestSearchFactsSubstringFallback:
    """Sem score semântico, fatos devem corresponder à consulta textual."""

    async def test_sem_score_aplica_filtro_substring(
        self, store: NativeInMemoryStore, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "backend.chat.agent_factory.get_store", AsyncMock(return_value=store)
        )
        await store.aput(
            ("user", "user-1", "memories"),
            "f1",
            {"content": "gosta de python", "metadata": {}},
        )
        await store.aput(
            ("user", "user-1", "memories"),
            "f2",
            {"content": "trabalha com rust", "metadata": {}},
        )

        hits = await _search_facts(
            "python", user_id="user-1", org_id="", workspace_id="", limit=10
        )

        assert [h.id for h in hits] == ["f1"]

    async def test_com_score_nao_reaplica_filtro(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Quando o store já devolveu ranking semântico (score presente),
        confiar nele — não filtrar de novo por substring, que poderia
        remover um resultado semanticamente relevante sem o termo literal."""

        class _ScoredItem:
            def __init__(self, key: str, value: JsonObject, score: float) -> None:
                self.key = key
                self.value = value
                self.score = score

        class _FakeScoredStore:
            async def asearch(
                self, ns: tuple[str, str, str], *, query: str, limit: int
            ) -> list[_ScoredItem]:
                return [
                    _ScoredItem("f1", {"content": "prefere respostas objetivas"}, 0.9)
                ]

        monkeypatch.setattr(
            "backend.chat.agent_factory.get_store",
            AsyncMock(return_value=_FakeScoredStore()),
        )

        hits = await _search_facts(
            "conciso", user_id="user-1", org_id="", workspace_id="", limit=10
        )

        assert [h.id for h in hits] == ["f1"]

    async def test_query_vazia_nao_filtra(
        self, store: NativeInMemoryStore, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "backend.chat.agent_factory.get_store", AsyncMock(return_value=store)
        )
        await store.aput(
            ("user", "user-1", "memories"),
            "f1",
            {"content": "fato um", "metadata": {}},
        )
        await store.aput(
            ("user", "user-1", "memories"),
            "f2",
            {"content": "fato dois", "metadata": {}},
        )

        hits = await _search_facts(
            "", user_id="user-1", org_id="", workspace_id="", limit=10
        )

        assert {h.id for h in hits} == {"f1", "f2"}
