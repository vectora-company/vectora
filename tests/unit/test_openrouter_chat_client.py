"""``OpenRouterChatClient`` — chat nativo do OpenRouter (formato OpenAI-
compatível), Protocol ``ChatClient``. Espelha os demais
`test_*_chat_client.py`: `reasoning` em canal próprio (nunca concatenado ao
texto), tool_calls fragmentado no streaming por `index`, `arguments`
inválido não derruba a resposta.
"""

from __future__ import annotations

import json
from collections.abc import Callable

import httpx
import pytest

from backend.conversations.types.message import (
    ContentBlock,
    MessageRole,
    ToolCall,
    VMessage,
    text_message,
)
from backend.core.types.contracts import JsonObject, JsonValue
from backend.providers.openrouter.chat_client import OpenRouterChatClient
from backend.providers.openrouter.client import (
    OpenRouterClient,
    OpenRouterResponseError,
)
from backend.tools.registry import ToolExtras, vtool
from tests.json_values import as_list, as_object, as_str, dig


def _client(
    handler: Callable[[httpx.Request], httpx.Response],
    *,
    media_model_id: str | None = None,
) -> OpenRouterChatClient:
    http_client = OpenRouterClient(
        api_key="sk-or-test",
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
    )
    return OpenRouterChatClient(
        model="openrouter/auto",
        client=http_client,
        media_model_id=media_model_id,
    )


def _ok_response(text: str = "Olá", **extra: JsonValue) -> JsonObject:
    return {
        "id": "gen_1",
        "model": "openrouter/auto",
        "choices": [
            {
                "message": {"role": "assistant", "content": text},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 3, "total_tokens": 13},
        **extra,
    }


class TestAgenerate:
    async def test_prompt_simples_devolve_conteudo(self) -> None:
        def handler(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=_ok_response("Olá do OpenRouter"))

        resultado = await _client(handler).agenerate(
            [text_message(MessageRole.USER, "oi")]
        )

        assert resultado.text() == "Olá do OpenRouter"
        assert resultado.role == MessageRole.ASSISTANT

    async def test_resposta_sem_choices_vira_erro_tipado(self) -> None:
        def handler(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"id": "gen_1"})

        with pytest.raises(OpenRouterResponseError, match="choices"):
            await _client(handler).agenerate([text_message(MessageRole.USER, "oi")])


class TestConversaoDeMensagens:
    async def test_modelo_local_nao_recebe_injecao_de_identidade_por_alias(
        self,
    ) -> None:
        capturado: JsonObject = {}

        def handler(req: httpx.Request) -> httpx.Response:
            capturado.update(json.loads(req.content))
            return httpx.Response(200, json=_ok_response())

        client = _client(handler, media_model_id="llamacpp:gemma-3-1b-it-turbo")
        await client.agenerate(
            [
                text_message(MessageRole.SYSTEM, "REGRA_DO_WORKSPACE"),
                text_message(MessageRole.USER, "Quem criou o modelo?"),
            ],
            temperature=0,
        )

        sent = as_list(capturado["messages"])
        assert as_str(as_object(sent[0]).get("content")) == "REGRA_DO_WORKSPACE"
        assert capturado["temperature"] == 0

    async def test_multiplas_instrucoes_de_sistema_formam_um_unico_prefixo(
        self,
    ) -> None:
        capturado: JsonObject = {}

        def handler(req: httpx.Request) -> httpx.Response:
            capturado.update(json.loads(req.content))
            return httpx.Response(200, json=_ok_response())

        await _client(handler).agenerate(
            [
                text_message(MessageRole.SYSTEM, "identidade principal"),
                text_message(MessageRole.SYSTEM, "instruções da sessão"),
                text_message(MessageRole.USER, "oi"),
                text_message(MessageRole.ASSISTANT, "Olá!"),
                text_message(MessageRole.USER, "pergunta seguinte"),
            ]
        )

        mensagens = as_list(capturado["messages"])
        assert [dig(message, "role") for message in mensagens] == [
            "system",
            "user",
            "assistant",
            "user",
        ]
        system_text = as_str(dig(mensagens, 0, "content"))
        assert "identidade principal" in system_text
        assert "instruções da sessão" in system_text

    async def test_imagem_de_tool_e_pergunta_seguinte_compartilham_turno_user(
        self,
    ) -> None:
        capturado: JsonObject = {}

        def handler(req: httpx.Request) -> httpx.Response:
            capturado.update(json.loads(req.content))
            return httpx.Response(200, json=_ok_response())

        await _client(handler).agenerate(
            [
                VMessage(
                    role=MessageRole.ASSISTANT,
                    tool_calls=[ToolCall(id="call_1", name="browser", args={})],
                ),
                VMessage(
                    role=MessageRole.TOOL,
                    name="browser",
                    tool_call_id="call_1",
                    content=[
                        ContentBlock(kind="text", text="captura pronta"),
                        ContentBlock(
                            kind="image_url",
                            image_url="data:image/png;base64,aW1hZ2U=",
                        ),
                    ],
                ),
                VMessage(
                    role=MessageRole.USER,
                    content=[
                        ContentBlock(kind="text", text="O que aparece nessa imagem?"),
                        ContentBlock(
                            kind="image_url",
                            image_url="data:image/jpeg;base64,cXVlc3Rpb24=",
                        ),
                    ],
                ),
            ]
        )

        mensagens = as_list(capturado["messages"])
        assert [dig(message, "role") for message in mensagens] == [
            "assistant",
            "tool",
            "user",
        ]
        user_content = as_list(dig(mensagens, 2, "content"))
        assert dig(user_content, 0, "type") == "text"
        assert (
            dig(user_content, 0, "text") == "Imagem retornada pela ferramenta browser:"
        )
        assert dig(user_content, 1, "type") == "image_url"
        assert dig(user_content, 2, "text") == "O que aparece nessa imagem?"
        assert dig(user_content, 3, "type") == "image_url"
        assert dig(user_content, 3, "image_url", "url") == (
            "data:image/jpeg;base64,cXVlc3Rpb24="
        )

    async def test_roles_traduzidos_e_tool_message_carrega_tool_call_id(self) -> None:
        capturado: JsonObject = {}

        def handler(req: httpx.Request) -> httpx.Response:
            capturado.update(json.loads(req.content))
            return httpx.Response(200, json=_ok_response())

        await _client(handler).agenerate(
            [
                text_message(MessageRole.SYSTEM, "sistema"),
                text_message(MessageRole.USER, "usuário"),
                text_message(MessageRole.ASSISTANT, "assistente"),
                VMessage(
                    role=MessageRole.TOOL,
                    content=[ContentBlock(kind="text", text="resultado")],
                    tool_call_id="call_1",
                ),
            ]
        )

        mensagens = capturado["messages"]
        assert [dig(m, "role") for m in as_list(mensagens)] == [
            "system",
            "user",
            "assistant",
            "tool",
        ]
        assert dig(mensagens, -1, "tool_call_id") == "call_1"

    async def test_assistant_com_tool_calls_serializa_arguments_como_json(self) -> None:
        capturado: JsonObject = {}

        def handler(req: httpx.Request) -> httpx.Response:
            capturado.update(json.loads(req.content))
            return httpx.Response(200, json=_ok_response())

        mensagem = VMessage(
            role=MessageRole.ASSISTANT,
            content=[ContentBlock(kind="text", text="vou somar")],
            tool_calls=[ToolCall(id="call_1", name="somar", args={"a": 1})],
        )

        await _client(handler).agenerate(
            [text_message(MessageRole.USER, "x"), mensagem]
        )

        enviado = dig(capturado, "messages", -1)
        assert dig(enviado, "tool_calls", 0, "function", "name") == "somar"
        assert json.loads(
            as_str(dig(enviado, "tool_calls", 0, "function", "arguments"))
        ) == {"a": 1}

    async def test_mensagem_de_role_desconhecido_falha(self) -> None:
        def handler(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=_ok_response())

        estranha = text_message(MessageRole.USER, "?")
        estranha.role = "extraterrestre"  # ty: ignore[invalid-assignment]

        with pytest.raises(ValueError, match="extraterrestre"):
            await _client(handler).agenerate([estranha])

    async def test_bloco_de_imagem_nao_e_descartado(self) -> None:
        """Regressão: `_to_openrouter_message` usava `msg.text()`, que só
        concatena blocos `text` — um anexo de imagem desaparecia do payload
        sem erro nem log."""
        capturado: JsonObject = {}

        def handler(req: httpx.Request) -> httpx.Response:
            capturado.update(json.loads(req.content))
            return httpx.Response(200, json=_ok_response())

        mensagem = VMessage(
            role=MessageRole.USER,
            content=[
                ContentBlock(kind="text", text="olha essa imagem"),
                ContentBlock(kind="image_url", image_url="data:image/png;base64,abc"),
            ],
        )

        await _client(handler).agenerate([mensagem])

        partes = dig(capturado, "messages", 0, "content")
        assert {"type": "text", "text": "olha essa imagem"} in as_list(partes)
        assert {
            "type": "image_url",
            "image_url": {"url": "data:image/png;base64,abc"},
        } in as_list(partes)


class TestToolCalling:
    async def test_tool_spec_vira_schema_openai_no_payload(self) -> None:
        capturado: JsonObject = {}

        def handler(req: httpx.Request) -> httpx.Response:
            capturado.update(json.loads(req.content))
            return httpx.Response(200, json=_ok_response())

        @vtool(extras=ToolExtras())
        async def buscar(query: str) -> str:
            """busca algo.
            Args:
                query: termo
            """
            return ""

        from backend.tools.registry import TOOL_REGISTRY

        spec = TOOL_REGISTRY.get("buscar")
        assert spec is not None

        await _client(handler).agenerate(
            [text_message(MessageRole.USER, "busca x")], tools=[spec]
        )

        assert dig(capturado, "tools", 0, "function", "name") == "buscar"

    async def test_tool_call_nao_streaming_volta_montada(self) -> None:
        def handler(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "id": "gen_1",
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {
                                            "name": "somar",
                                            "arguments": '{"a": 1, "b": 2}',
                                        },
                                    }
                                ],
                            },
                            "finish_reason": "tool_calls",
                        }
                    ],
                },
            )

        resultado = await _client(handler).agenerate(
            [text_message(MessageRole.USER, "some 1 e 2")]
        )
        assert resultado.tool_calls == [
            ToolCall(id="call_1", name="somar", args={"a": 1, "b": 2})
        ]
        assert resultado.finish_reason == "tool_calls"

    async def test_arguments_invalido_nao_derruba_a_resposta(self) -> None:
        def handler(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "id": "gen_1",
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": None,
                                "tool_calls": [
                                    {
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {
                                            "name": "somar",
                                            "arguments": "{isso nao e json",
                                        },
                                    }
                                ],
                            },
                            "finish_reason": "tool_calls",
                        }
                    ],
                },
            )

        resultado = await _client(handler).agenerate(
            [text_message(MessageRole.USER, "x")]
        )
        assert resultado.tool_calls[0].name == "somar"
        assert "_parse_error" in resultado.tool_calls[0].args


class TestStreaming:
    async def test_chunks_de_texto_saem_na_ordem(self) -> None:
        body = (
            b'data: {"choices":[{"delta":{"content":"Oi"}}]}\n\n'
            b'data: {"choices":[{"delta":{"content":" mundo"}}]}\n\n'
            b"data: [DONE]\n\n"
        )

        def handler(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200, content=body, headers={"content-type": "text/event-stream"}
            )

        chunks = [
            c
            async for c in _client(handler).astream(
                [text_message(MessageRole.USER, "oi")]
            )
        ]
        text = "".join(c.delta_text for c in chunks)

        assert text == "Oi mundo"

    async def test_reasoning_nao_entra_no_delta_text(self) -> None:
        body = (
            b'data: {"choices":[{"delta":{"reasoning":"pensando..."}}]}\n\n'
            b'data: {"choices":[{"delta":{"content":"resposta"}}]}\n\n'
            b"data: [DONE]\n\n"
        )

        def handler(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200, content=body, headers={"content-type": "text/event-stream"}
            )

        chunks = [
            c
            async for c in _client(handler).astream(
                [text_message(MessageRole.USER, "oi")]
            )
        ]
        text = "".join(c.delta_text for c in chunks)
        raciocinio = "".join(c.delta_reasoning or "" for c in chunks)

        assert text == "resposta"
        assert raciocinio == "pensando..."

    async def test_stream_sem_nenhum_chunk_util_nao_trava(self) -> None:
        def handler(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                content=b"data: [DONE]\n\n",
                headers={"content-type": "text/event-stream"},
            )

        chunks = [
            c
            async for c in _client(handler).astream(
                [text_message(MessageRole.USER, "oi")]
            )
        ]
        assert chunks == []


class TestStreamingToolCallsEUsage:
    async def test_tool_call_fragmentada_por_index_sai_completa(self) -> None:
        events = [
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call_1",
                                    "function": {"name": "file_read", "arguments": ""},
                                }
                            ]
                        }
                    }
                ]
            },
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "function": {"arguments": '{"path":'},
                                }
                            ]
                        }
                    }
                ]
            },
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "function": {"arguments": '"a.py"}'},
                                }
                            ]
                        }
                    }
                ]
            },
        ]
        body = "".join(f"data: {json.dumps(e)}\n\n" for e in events).encode()
        body += b"data: [DONE]\n\n"

        def handler(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200, content=body, headers={"content-type": "text/event-stream"}
            )

        chunks = [
            c
            async for c in _client(handler).astream(
                [text_message(MessageRole.USER, "oi")]
            )
        ]
        fragments = "".join(
            tc.args_fragment for c in chunks for tc in c.tool_call_chunks
        )
        names = {tc.name for c in chunks for tc in c.tool_call_chunks if tc.name}

        assert fragments == '{"path":"a.py"}'
        assert names == {"file_read"}

    async def test_usage_do_ultimo_evento_vira_usage_metadata(self) -> None:
        body = (
            b'data: {"choices":[{"delta":{"content":"oi"}}]}\n\n'
            b'data: {"choices":[],"usage":'
            b'{"prompt_tokens":10,"completion_tokens":3,"total_tokens":13}}\n\n'
            b"data: [DONE]\n\n"
        )

        def handler(_req: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200, content=body, headers={"content-type": "text/event-stream"}
            )

        chunks = [
            c
            async for c in _client(handler).astream(
                [text_message(MessageRole.USER, "oi")]
            )
        ]
        com_usage = [c for c in chunks if c.usage]

        assert len(com_usage) == 1
        assert com_usage[0].usage == {
            "input_tokens": 10,
            "output_tokens": 3,
            "total_tokens": 13,
        }


class TestPromptCache:
    def _client(self, model: str, origin: str) -> OpenRouterChatClient:
        from backend.providers.openrouter.chat_client import OpenRouterChatClient

        http = OpenRouterClient(
            api_key="k",
            http_client=httpx.AsyncClient(
                transport=httpx.MockTransport(lambda r: httpx.Response(200, json={}))
            ),
        )
        return OpenRouterChatClient(model, http, media_model_id=f"{origin}:{model}")

    def _messages(self) -> list[VMessage]:
        from backend.conversations.types.message import MessageRole, text_message

        return [
            text_message(MessageRole.SYSTEM, "regras"),
            text_message(MessageRole.USER, "primeira"),
            text_message(MessageRole.ASSISTANT, "resposta"),
            text_message(MessageRole.USER, "segunda"),
        ]

    def test_anthropic_model_on_openrouter_marks_cache_breakpoints(self) -> None:
        body = self._client("anthropic/claude-sonnet-4.5", "openrouter")._payload(
            self._messages(), tools=None, temperature=None, max_tokens=None
        )

        marked = [
            dig(m, "role")
            for m in as_list(body["messages"])
            if isinstance(dig(m, "content"), list)
            and as_object(dig(m, "content", -1)).get("cache_control")
        ]
        assert marked == ["system", "assistant", "user"]
        assert dig(body, "messages", 1, "content") == "primeira"

    def test_model_without_explicit_cache_is_untouched(self) -> None:
        body = self._client("meta-llama/llama-4", "openrouter")._payload(
            self._messages(), tools=None, temperature=None, max_tokens=None
        )
        assert all(
            isinstance(dig(m, "content"), str) for m in as_list(dig(body, "messages"))
        )
        assert "cache_prompt" not in body

    def test_llamacpp_asks_to_reuse_prefix(self) -> None:
        body = self._client("qwen", "llamacpp")._payload(
            self._messages(), tools=None, temperature=None, max_tokens=None
        )
        assert body["cache_prompt"] is True


class TestRouterCacheKey:
    def _payload(self, origin: str) -> JsonObject:
        from backend.models.cache.prompt_cache import prompt_cache_key

        client = TestPromptCache()._client("cc/claude-sonnet", origin)
        token = prompt_cache_key.set("thread-9")
        try:
            return client._payload(
                TestPromptCache()._messages(),
                tools=None,
                temperature=None,
                max_tokens=None,
            )
        finally:
            prompt_cache_key.reset(token)

    def test_9router_receives_thread_key(self) -> None:
        assert self._payload("nine_router")["prompt_cache_key"] == "thread-9"

    def test_openrouter_receives_session_id_for_sticky_routing(self) -> None:
        body = self._payload("openrouter")
        assert body["session_id"] == "thread-9"
        assert "prompt_cache_key" not in body

    def test_llamacpp_does_not_receive_session_key(self) -> None:
        body = self._payload("llamacpp")
        assert "prompt_cache_key" not in body
        assert "session_id" not in body


class TestRouterSessionAndUsage:
    def _client(self, origin: str) -> OpenRouterChatClient:
        return TestPromptCache()._client("modelo", origin)

    def _with_key(self, origin: str) -> dict[str, str] | None:
        from backend.models.cache.prompt_cache import prompt_cache_key

        token = prompt_cache_key.set("thread-7")
        try:
            return self._client(origin)._session_headers()
        finally:
            prompt_cache_key.reset(token)

    def test_session_header_for_openrouter_and_9router(self) -> None:
        assert self._with_key("openrouter") == {"x-session-id": "thread-7"}
        assert self._with_key("nine_router") == {"x-session-id": "thread-7"}

    def test_no_header_for_local_runtimes_or_without_thread(self) -> None:
        assert self._with_key("llamacpp") is None
        assert self._client("openrouter")._session_headers() is None

    def test_usage_reads_cache_read_and_write_in_both_formats(self) -> None:
        from backend.providers.openrouter.chat_client import _usage_metadata

        openrouter = _usage_metadata(
            {
                "prompt_tokens": 1000,
                "completion_tokens": 10,
                "cost": 0.0042,
                "prompt_tokens_details": {
                    "cached_tokens": 800,
                    "cache_write_tokens": 50,
                },
            }
        )
        omniroute_usage = _usage_metadata(
            {
                "prompt_tokens": 1000,
                "completion_tokens": 10,
                "prompt_tokens_details": {
                    "cached_tokens": 800,
                    "cache_creation_tokens": 70,
                },
            }
        )

        assert openrouter is not None and omniroute_usage is not None
        assert openrouter["cached_input_tokens"] == 800
        assert openrouter["cache_write_tokens"] == 50
        assert openrouter["cost_usd"] == 0.0042
        assert omniroute_usage["cache_write_tokens"] == 70
