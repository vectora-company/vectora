"""``OllamaChatClient`` — chat nativo do Ollama (``POST /api/chat``),
implementa o Protocol ``ChatClient`` (``backend/llm/base.py``), consumido
diretamente pelo motor nativo (``backend/engine/conversation_loop.py``).

Dois invariantes da API do Ollama que o parser respeita:
- `thinking` nunca entra no texto da mensagem — vira `VMessageChunk.
  delta_reasoning`/bloco `reasoning`, concatenar misturaria raciocínio e
  resposta na tela.
- Imagem vai no array `images` em base64 **puro**, sem o prefixo `data:` —
  mandar no formato de content block da OpenAI faz o modelo não ver a
  imagem.

Streaming é NDJSON (não SSE) — um objeto por linha até `done: true`,
já resolvido pelo `OllamaClient.stream_ndjson`.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import TYPE_CHECKING

from backend.conversations.types.message import (
    ContentBlock,
    MessageRole,
    ToolCall,
    ToolCallChunk,
    VMessage,
    VMessageChunk,
    coerce_json_object,
    merge_system_messages,
)
from backend.core.types.contracts import (
    JsonObject,
    int_or_zero,
    object_or_empty,
    objects_in,
    text_or_empty,
)
from backend.models.media.media_parts import AcceptedMedia, prepare_content
from backend.providers.ollama.client import OllamaClient, OllamaResponseError
from backend.tools.tool_schema import chat_completions_tool

if TYPE_CHECKING:
    from backend.tools.registry import ToolSpec

_ROLE_POR_TIPO = {
    MessageRole.SYSTEM: "system",
    MessageRole.USER: "user",
    MessageRole.ASSISTANT: "assistant",
    MessageRole.TOOL: "tool",
}


def _split_conteudo(
    msg: VMessage, accepted: AcceptedMedia | None = None
) -> tuple[str, list[str]]:
    """Devolve `(texto, imagens_base64_puras)` — o prefixo
    `data:image/...;base64,` é removido, o Ollama espera só o payload."""
    texto_partes: list[str] = []
    imagens: list[str] = []
    for bloco in prepare_content(msg.content, accepted or {}):
        if bloco.kind == "text" and bloco.text:
            texto_partes.append(bloco.text)
        elif bloco.kind == "image_url" and bloco.image_url:
            bruto = bloco.image_url
            imagens.append(bruto.split(",", 1)[-1] if "," in bruto else bruto)
        elif bloco.kind == "media" and bloco.media_data_url:
            bruto = bloco.media_data_url
            imagens.append(bruto.split(",", 1)[-1] if "," in bruto else bruto)
    return "".join(texto_partes), imagens


def _to_ollama_message(
    msg: VMessage, accepted: AcceptedMedia | None = None
) -> JsonObject:
    role = _ROLE_POR_TIPO.get(msg.role)
    if role is None:
        erro = f"Mensagem de role {msg.role!r} não tem equivalente no Ollama"
        raise ValueError(erro)

    texto, imagens = _split_conteudo(msg, accepted)
    saida: JsonObject = {"role": role, "content": texto}
    if imagens:
        saida["images"] = [*imagens]

    if role == "assistant" and msg.tool_calls:
        saida["tool_calls"] = [
            {"function": {"name": tc.name, "arguments": tc.args}}
            for tc in msg.tool_calls
        ]
    return saida


def _parse_tool_calls(bruto: list[JsonObject]) -> list[ToolCall]:
    """`arguments` vem como objeto no Ollama moderno e como string no
    antigo — aceitar os dois evita quebrar contra servidor desatualizado."""
    chamadas: list[ToolCall] = []
    for item in bruto or []:
        funcao = object_or_empty(item.get("function"))
        args = funcao.get("arguments")
        raw = args if isinstance(args, str) else None
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except json.JSONDecodeError:
                # O texto original segue em ``raw`` para o erro de leitura.
                args = None
        elif args is None:
            args = {}
        chamadas.append(
            ToolCall(
                id=str(item.get("id") or ""),
                name=str(funcao.get("name") or ""),
                args=coerce_json_object(args, raw=raw),
            )
        )
    return chamadas


class OllamaChatClient:
    """Chat client nativo do Ollama — implementa o Protocol ``ChatClient``,
    async-only (CLAUDE.md regra 10)."""

    def __init__(
        self,
        model: str,
        client: OllamaClient,
        *,
        media_model_id: str | None = None,
    ) -> None:
        self.model = model
        self.client = client
        self.media_model_id = media_model_id or f"ollama:{model}"

    def _payload(
        self,
        messages: list[VMessage],
        *,
        tools: list[ToolSpec] | None,
        temperature: float | None,
        max_tokens: int | None,
        accepted: AcceptedMedia | None = None,
    ) -> JsonObject:
        from backend.settings import settings

        payload_tool_specs = tools or []
        ollama_messages = [
            _to_ollama_message(message, accepted)
            for message in merge_system_messages(messages)
        ]
        corpo: JsonObject = {
            "model": self.model,
            "messages": [*ollama_messages],
        }
        predict_limit = max_tokens
        if predict_limit is None:
            predict_limit = (
                min(settings.ollama_num_predict, 256)
                if tools
                else settings.ollama_num_predict
            )
        options: JsonObject = {
            "num_ctx": settings.ollama_num_ctx,
            "num_predict": predict_limit,
        }
        if temperature is not None:
            options["temperature"] = temperature
        corpo["options"] = options
        if payload_tool_specs:
            corpo["tools"] = [chat_completions_tool(t) for t in payload_tool_specs]
        return corpo

    async def _accepted_media(self, messages: list[VMessage]) -> AcceptedMedia:
        if not any(
            block.kind == "media" and (block.media_data_url or block.media_preview_urls)
            for message in messages
            for block in message.content
        ):
            return {}
        from backend.models.media.media_parts import resolve_native_media

        return await resolve_native_media(self.media_model_id)

    @staticmethod
    def _mensagem_da_resposta(corpo: JsonObject) -> JsonObject:
        mensagem = corpo.get("message")
        if not isinstance(mensagem, dict):
            msg = (
                "Ollama respondeu sem `message` — resposta inutilizável "
                f"(model={corpo.get('model')!r})"
            )
            raise OllamaResponseError(msg)
        return mensagem

    async def agenerate(
        self,
        messages: list[VMessage],
        *,
        tools: list[ToolSpec] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> VMessage:
        accepted = await self._accepted_media(messages)
        corpo = self._payload(
            messages,
            tools=tools,
            temperature=temperature,
            max_tokens=max_tokens,
            accepted=accepted,
        )
        corpo["stream"] = False
        resposta = await self.client.post_json("/api/chat", corpo)
        mensagem = self._mensagem_da_resposta(resposta)

        texto = text_or_empty(mensagem.get("content"))
        chamadas = _parse_tool_calls(objects_in(mensagem.get("tool_calls")))
        content: list[ContentBlock] = []
        raciocinio = text_or_empty(mensagem.get("thinking"))
        if raciocinio:
            content.append(ContentBlock(kind="reasoning", reasoning_text=raciocinio))
        if texto:
            content.append(ContentBlock(kind="text", text=texto))

        return VMessage(
            role=MessageRole.ASSISTANT,
            content=content,
            tool_calls=chamadas,
            finish_reason="tool_calls" if chamadas else "stop",
        )

    async def astream(
        self,
        messages: list[VMessage],
        *,
        tools: list[ToolSpec] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[VMessageChunk]:
        accepted = await self._accepted_media(messages)
        corpo = self._payload(
            messages,
            tools=tools,
            temperature=temperature,
            max_tokens=max_tokens,
            accepted=accepted,
        )
        proximo_index = 0

        async for evento in self.client.stream_ndjson("/api/chat", corpo):
            mensagem = object_or_empty(evento.get("message"))

            raciocinio = text_or_empty(mensagem.get("thinking"))
            if raciocinio:
                yield VMessageChunk(delta_reasoning=raciocinio)

            texto = text_or_empty(mensagem.get("content"))
            if texto:
                yield VMessageChunk(delta_text=texto)

            for chamada in _parse_tool_calls(objects_in(mensagem.get("tool_calls"))):
                # Ollama não fragmenta argumentos de tool call — chega
                # sempre completo num único chunk, igual ao Gemini.
                yield VMessageChunk(
                    tool_call_chunks=[
                        ToolCallChunk(
                            index=proximo_index,
                            id=chamada.id or None,
                            name=chamada.name,
                            args_fragment=json.dumps(chamada.args, ensure_ascii=False),
                        )
                    ]
                )
                proximo_index += 1

            if evento.get("done"):
                entrada = int_or_zero(evento.get("prompt_eval_count"))
                saida = int_or_zero(evento.get("eval_count"))
                if entrada or saida:
                    yield VMessageChunk(
                        usage={
                            "input_tokens": entrada,
                            "output_tokens": saida,
                            "total_tokens": entrada + saida,
                        }
                    )
