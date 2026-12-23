"""Contrato do adaptador Python sobre a Engine, sem rede nem provider real."""

from __future__ import annotations

import types
from collections.abc import AsyncIterator
from typing import Any

import pytest

from backend.engine_binding import core
from backend.engine_binding.core import provider_settings
from backend.engine_binding.harness import EngineHarness
from backend.engine_binding.llm import EngineChatClient, EngineEmbeddings, EngineRerank
from backend.engine_binding.storage import EngineStorage, engine_db_path
from backend.vtypes.documents import Document
from backend.vtypes.message import ContentBlock, MessageRole, VMessage


def _fake_module() -> types.ModuleType:
    module = types.ModuleType("vectora_engine")
    for name, version in core.EXPECTED_CONTRACTS.items():
        setattr(module, name, lambda version=version: version)

    async def embed(settings: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
        assert settings["protocol"] == "cohere"
        return {
            "embeddings": [[0.1, 0.2]] * len(request["texts"]),
            "dimensions": 2,
            "usage": {"input_tokens": 3},
        }

    async def rerank(settings: dict[str, Any], request: dict[str, Any]) -> dict[str, Any]:
        return {"results": [{"index": 1, "score": 0.9}, {"index": 0, "score": 0.4}]}

    async def native_chat_complete(
        settings: dict[str, Any], request: dict[str, Any]
    ) -> dict[str, Any]:
        assert settings["provider"] == "anthropic"
        return {
            "content": "olá",
            "tool_calls": [],
            "finish_reason": "stop",
            "usage": {"input_tokens": 2, "output_tokens": 1, "total_tokens": 3},
        }

    async def native_chat_stream(
        settings: dict[str, Any], request: dict[str, Any]
    ) -> AsyncIterator[dict[str, Any]]:
        yield {"type": "text_delta", "text": "ol"}
        yield {"type": "text_delta", "text": "á"}
        yield {"type": "completed", "finish_reason": "stop"}

    module.embed = embed  # ty: ignore[missing-attribute]
    module.rerank = rerank  # ty: ignore[missing-attribute]
    module.native_chat_complete = native_chat_complete  # ty: ignore[missing-attribute]
    module.native_chat_stream = native_chat_stream  # ty: ignore[missing-attribute]
    return module


@pytest.fixture(autouse=True)
def fake_engine(monkeypatch: pytest.MonkeyPatch) -> types.ModuleType:
    module = _fake_module()
    monkeypatch.setattr(core, "_cached_module", module)
    monkeypatch.setattr(core, "_cached_contracts", None)
    return module


def test_contracts_are_asserted() -> None:
    contracts = core.assert_engine_contracts()
    assert contracts.versions["model_tool_loop_contract_version"] == 3


def test_contract_mismatch_fails_loud(fake_engine: types.ModuleType) -> None:
    fake_engine.chat_contract_version = lambda: 99  # ty: ignore[missing-attribute]
    with pytest.raises(core.EngineContractError, match="chat_contract_version"):
        core.assert_engine_contracts(fake_engine)


@pytest.mark.asyncio
async def test_embeddings_go_through_engine() -> None:
    embeddings = EngineEmbeddings(
        model="embed-model",
        settings=provider_settings("cohere", api_key="fixture"),
    )
    assert await embeddings.aembed_documents(["a", "b"]) == [[0.1, 0.2], [0.1, 0.2]]
    assert await embeddings.aembed_query("a") == [0.1, 0.2]


@pytest.mark.asyncio
async def test_rerank_preserves_documents() -> None:
    rerank = EngineRerank(
        model="rerank-model",
        settings=provider_settings("cohere", api_key="fixture"),
        top_n=2,
    )
    docs = [Document(page_content="um"), Document(page_content="dois")]
    ranked = await rerank.acompress(docs, "consulta")
    assert [doc.page_content for doc in ranked] == ["dois", "um"]
    assert ranked[0].metadata["rerank_score"] == 0.9


@pytest.mark.asyncio
async def test_chat_complete_and_stream_go_through_engine() -> None:
    client = EngineChatClient(
        model="fixture",
        settings=provider_settings("anthropic", api_key="fixture"),
        native=True,
    )
    messages = [
        VMessage(
            role=MessageRole.USER,
            content=[ContentBlock(kind="text", text="oi")],
        )
    ]
    message = await client.agenerate(messages)
    assert message.text() == "olá"
    chunks = [chunk async for chunk in client.astream(messages)]
    assert "".join(chunk.delta_text for chunk in chunks) == "olá"


def test_engine_db_is_dedicated(tmp_path: Any) -> None:
    assert engine_db_path(tmp_path).name == "engine.db"
    storage = EngineStorage(db_path=engine_db_path(tmp_path), config={})
    assert storage.db_path.endswith("engine.db")


def test_policy_shadow_never_blocks(fake_engine: types.ModuleType) -> None:
    def authorize(*args: Any) -> dict[str, Any]:
        raise RuntimeError("tool sem classificação")

    fake_engine.authorize_tool_dispatch = authorize  # ty: ignore[missing-attribute]
    harness = EngineHarness()
    assert (
        harness.policy_shadow(
            lifecycle={}, completion={}, contracts=[], snapshot={}, host_allowed=True
        )
        is None
    )
