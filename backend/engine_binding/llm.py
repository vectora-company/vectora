"""Embeddings, rerank e chat do backend executados pela Engine."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Coroutine
from typing import TYPE_CHECKING, cast

from backend.conversations.types.message import (
    ContentBlock,
    MessageRole,
    ToolCall,
    ToolCallChunk,
    VMessage,
    VMessageChunk,
)
from backend.core.types.contracts import (
    JsonObject,
    JsonValue,
    UsageSnapshot,
    object_or_empty,
)
from backend.engine_binding.core import (
    ProviderSettings,
    assert_engine_contracts,
    engine_module,
)
from backend.files.types.documents import Document

if TYPE_CHECKING:
    from backend.tools.registry import ToolSpec

# Provider do produto -> protocolo de embedding/rerank da Engine.
EMBEDDING_PROTOCOLS = {
    "cohere": "cohere",
    "voyage": "voyage",
    "openai": "open_ai_compatible",
    "openrouter": "open_router",
    "ollama": "ollama",
    "llamacpp": "open_ai_compatible",
    "nine_router": "open_ai_compatible",
    "dmr": "open_ai_compatible",
}
RERANK_PROTOCOLS = {
    "cohere": "cohere",
    "voyage": "voyage",
    "openrouter": "open_router",
    "llamacpp": "llama_server",
}
NATIVE_CHAT_PROTOCOLS = {
    "openai": "openai_responses",
    "anthropic": "anthropic",
    "google_genai": "google",
    "cohere": "cohere",
    "ollama": "ollama",
}


def _run_sync[ResultT](coro: Coroutine[None, None, ResultT]) -> ResultT:
    """Executa a chamada assíncrona da Engine a partir de caller síncrono."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    raise RuntimeError(
        "embedding síncrono da Engine chamado dentro do event loop; "
        "use aembed_documents/aembed_query"
    )


class EngineEmbeddings:
    """Implementa o protocolo ``Embeddings`` chamando ``vectora_engine.embed``."""

    def __init__(self, *, model: str, settings: ProviderSettings) -> None:
        assert_engine_contracts()
        self.model = model
        self.settings = settings
        self.last_usage: UsageSnapshot | None = None

    async def _embed(self, texts: list[str], input_type: str) -> list[list[float]]:
        if not texts:
            return []
        result = await engine_module().embed(
            self.settings.to_engine(),
            {
                "contract_version": 1,
                "model": self.model,
                "texts": texts,
                "input_type": input_type,
            },
        )
        raw_vectors = result.get("embeddings")
        vectors = raw_vectors if isinstance(raw_vectors, list) else []
        dimensions = result.get("dimensions")
        if len(vectors) != len(texts):
            raise RuntimeError(
                f"Engine devolveu {len(vectors)} vetores para {len(texts)} textos"
            )
        if any(
            not isinstance(vector, list)
            or (isinstance(dimensions, int) and len(vector) != dimensions)
            or any(not isinstance(value, int | float) for value in vector)
            for vector in vectors
        ):
            raise RuntimeError(
                "Engine devolveu vetor inválido ou com dimensão divergente"
            )
        self.last_usage = _usage_from_engine(object_or_empty(result.get("usage")))
        return [[float(value) for value in vector] for vector in vectors]

    async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
        return await self._embed(texts, "document")

    async def aembed_query(self, text: str) -> list[float]:
        vectors = await self._embed([text], "query")
        return vectors[0]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return _run_sync(self.aembed_documents(texts))

    def embed_query(self, text: str) -> list[float]:
        return _run_sync(self.aembed_query(text))


class EngineRerank:
    """Rerank pela Engine preservando documentos e metadados do produto."""

    def __init__(
        self, *, model: str, settings: ProviderSettings, top_n: int = 5
    ) -> None:
        assert_engine_contracts()
        self.model = model
        self.settings = settings
        self.top_n = top_n

    async def acompress(self, documents: list[Document], query: str) -> list[Document]:
        if not documents:
            return []
        result = await engine_module().rerank(
            self.settings.to_engine(),
            {
                "contract_version": 1,
                "model": self.model,
                "query": query,
                "documents": [doc.page_content for doc in documents],
                "top_n": min(self.top_n, len(documents)),
            },
        )
        ranked: list[Document] = []
        for item in result.get("results") or []:
            index = int(item["index"])
            if not 0 <= index < len(documents):
                raise RuntimeError(
                    f"Engine devolveu índice de rerank inválido: {index}"
                )
            doc = documents[index]
            metadata = dict(doc.metadata)
            metadata["rerank_score"] = float(item.get("score", 0.0))
            ranked.append(Document(page_content=doc.page_content, metadata=metadata))
        return ranked

    def compress_documents(
        self, documents: list[Document], query: str
    ) -> list[Document]:
        return _run_sync(self.acompress(documents, query))


def _message_to_engine(message: VMessage) -> JsonObject:
    content: list[JsonObject] = []
    for block in message.content:
        if block.kind == "text" and block.text:
            content.append({"type": "text", "text": block.text})
        elif block.kind == "image_url" and block.image_url:
            content.append({"type": "image_url", "image_url": {"url": block.image_url}})
        elif block.is_textual and block.text:
            content.append({"type": "text", "text": block.text})
    payload: JsonObject = {"role": message.role.value}
    payload["content"] = cast("JsonValue", content or message.model_text())
    if message.tool_calls:
        payload["tool_calls"] = [
            {
                "id": call.id,
                "type": "function",
                "function": {"name": call.name, "arguments": call.args},
            }
            for call in message.tool_calls
        ]
    if message.tool_call_id:
        payload["tool_call_id"] = message.tool_call_id
    return payload


def _tool_to_engine(tool: ToolSpec) -> JsonObject:
    return cast("JsonObject", dict(tool.openai_schema()))


def _usage_from_engine(raw: JsonObject | None) -> UsageSnapshot | None:
    if not raw:
        return None

    def token_count(field: str) -> int:
        value = raw.get(field)
        if isinstance(value, int | float):
            return max(0, int(value))
        if isinstance(value, str):
            try:
                return max(0, int(value))
            except ValueError:
                return 0
        return 0

    usage: UsageSnapshot = {
        "input_tokens": token_count("input_tokens"),
        "output_tokens": token_count("output_tokens"),
        "total_tokens": token_count("total_tokens"),
        "cached_input_tokens": token_count("cached_input_tokens"),
        "cache_write_tokens": token_count("cache_write_tokens"),
    }
    cost = raw.get("cost_usd", raw.get("cost"))
    if isinstance(cost, int | float):
        usage["cost_usd"] = float(cost)
    return usage


def _completion_to_message(result: JsonObject) -> VMessage:
    blocks: list[ContentBlock] = []
    if result.get("reasoning"):
        blocks.append(
            ContentBlock(kind="reasoning", reasoning_text=str(result["reasoning"]))
        )
    if result.get("content"):
        blocks.append(ContentBlock(kind="text", text=str(result["content"])))
    raw_calls = result.get("tool_calls")
    calls: list[ToolCall] = []
    if isinstance(raw_calls, list):
        for raw_call in raw_calls:
            if not isinstance(raw_call, dict):
                continue
            function = object_or_empty(raw_call.get("function", {}))
            raw_args = function.get("arguments", raw_call.get("arguments", {}))
            calls.append(
                ToolCall(
                    id=str(raw_call.get("id") or ""),
                    name=str(function.get("name") or raw_call.get("name") or ""),
                    args=object_or_empty(raw_args),
                )
            )
    finish_reason = result.get("finish_reason")
    return VMessage(
        role=MessageRole.ASSISTANT,
        content=blocks,
        tool_calls=calls,
        finish_reason=finish_reason if isinstance(finish_reason, str) else None,
    )


class EngineChatClient:
    """Implementa ``ChatClient`` sobre ``native_chat_*``/``chat_*`` da Engine.

    Sem troca silenciosa de provider: uma única configuração por cliente.
    A troca explícita de modelo de visão continua no ``FallbackChatClient``.
    """

    def __init__(
        self,
        *,
        model: str,
        settings: ProviderSettings,
        native: bool,
        media_model_id: str | None = None,
    ) -> None:
        assert_engine_contracts()
        self.model = model
        self.settings = settings
        self.native = native
        self.media_model_id = media_model_id
        self.last_usage: UsageSnapshot | None = None

    def _request(
        self,
        messages: list[VMessage],
        tools: list[ToolSpec] | None,
        temperature: float | None,
        max_tokens: int | None,
    ) -> JsonObject:
        request: JsonObject = {
            "contract_version": 1,
            "model": self.model,
            "messages": [_message_to_engine(message) for message in messages],
        }
        if tools:
            request["tools"] = [_tool_to_engine(tool) for tool in tools]
        options: JsonObject = {}
        if temperature is not None:
            options["temperature"] = temperature
        if max_tokens is not None:
            options["max_tokens"] = max_tokens
        if options:
            request["options"] = options
        return request

    async def agenerate(
        self,
        messages: list[VMessage],
        *,
        tools: list[ToolSpec] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> VMessage:
        binding = engine_module()
        request = self._request(messages, tools, temperature, max_tokens)
        if self.native:
            result = await binding.native_chat_complete(
                self.settings.to_native_chat(), request
            )
        else:
            result = await binding.chat_complete(self.settings.to_engine(), request)
        self.last_usage = _usage_from_engine(result.get("usage"))
        return _completion_to_message(result)

    async def astream(
        self,
        messages: list[VMessage],
        *,
        tools: list[ToolSpec] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[VMessageChunk]:
        binding = engine_module()
        request = self._request(messages, tools, temperature, max_tokens)
        stream = (
            binding.native_chat_stream(self.settings.to_native_chat(), request)
            if self.native
            else binding.chat_stream(self.settings.to_engine(), request)
        )
        async for event in stream:
            kind = event.get("type")
            if kind == "text_delta":
                yield VMessageChunk(delta_text=str(event.get("text") or ""))
            elif kind == "reasoning_delta":
                yield VMessageChunk(delta_reasoning=str(event.get("text") or ""))
            elif kind == "tool_call_delta":
                yield VMessageChunk(
                    tool_call_chunks=[
                        ToolCallChunk(
                            index=int(event.get("index") or 0),
                            id=event.get("id"),
                            name=event.get("name"),
                            args_fragment=str(event.get("arguments") or ""),
                        )
                    ]
                )
            elif kind == "usage":
                self.last_usage = _usage_from_engine(event.get("usage") or event)
                yield VMessageChunk(usage=self.last_usage)
            elif kind == "completed":
                usage = _usage_from_engine(event.get("usage"))
                if usage is not None:
                    self.last_usage = usage
                yield VMessageChunk(
                    finish_reason=event.get("finish_reason"), usage=usage
                )
