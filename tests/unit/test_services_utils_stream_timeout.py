"""``backend/llm/fallback_chat_client::load_chat_client`` — nenhum provider pode
impor timeout de silêncio entre chunks. Modelos de raciocínio (reasoning)
ficam minutos "pensando" sem emitir nenhum token — isso é comportamento
normal, não falha de conexão.

"openai", "openrouter" e "nine_router" usam a Engine, que controla
o timeout HTTP diretamente — sem nenhum timeout de silêncio entre chunks
imposto por biblioteca externa. Não há mais nenhum caminho de código capaz
de instanciar um chat model de terceiros, então o guard de regressão vira
o próprio isinstance positivo no adapter da Engine.
"""

from __future__ import annotations

import pytest

from backend.core.config.env import GetEnvError
from backend.providers.fallback_chat_client import load_chat_client


def test_openai_usa_cliente_nativo_e_nao_chat_openai(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifica o comportamento de openai usa cliente nativo e nao chat openai."""
    from backend.engine_binding.llm import EngineChatClient

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    modelo = load_chat_client("openai:gpt-5")

    assert isinstance(modelo, EngineChatClient)
    assert modelo.native is True


def test_openrouter_usa_cliente_nativo_e_nao_chat_openai(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifica o comportamento de openrouter usa cliente nativo e nao chat openai."""
    from backend.engine_binding.llm import EngineChatClient

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-test")

    modelo = load_chat_client("openrouter:openrouter/auto")

    assert isinstance(modelo, EngineChatClient)


def test_openrouter_sem_api_key_levanta_erro_claro(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifica o comportamento de openrouter sem api key levanta erro claro."""
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)

    with pytest.raises(GetEnvError, match="OPENROUTER_API_KEY"):
        load_chat_client("openrouter:openrouter/auto")


def test_nine_router_reusa_cliente_nativo_do_openrouter_com_base_url_trocada(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """9Router fala protocolo OpenAI-compatible e usa a Engine com o endpoint
    configurado pelo host."""
    from backend.engine_binding.llm import EngineChatClient
    from backend.settings import settings

    monkeypatch.setattr(settings, "nine_router_base_url", "http://localhost:20128/v1")
    monkeypatch.setattr(settings, "nine_router_api_key", "9r-test-key")

    modelo = load_chat_client("nine_router:cc/claude-opus-4-7")

    assert isinstance(modelo, EngineChatClient)
    assert modelo.settings.base_url == "http://localhost:20128/v1"
    assert modelo.model == "cc/claude-opus-4-7"


def test_nine_router_sem_config_levanta_erro_claro(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifica o comportamento de nine router sem config levanta erro claro."""
    from backend.settings import settings

    monkeypatch.setattr(settings, "nine_router_base_url", None)
    monkeypatch.setattr(settings, "nine_router_api_key", None)

    with pytest.raises(ValueError, match="9Router"):
        load_chat_client("nine_router:cc/claude-opus-4-7")


def test_ollama_usa_cliente_nativo_e_nao_init_chat_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verifica o comportamento de ollama usa cliente nativo e nao init chat model."""
    from backend.engine_binding.llm import EngineChatClient
    from backend.settings import settings

    monkeypatch.setattr(settings, "ollama_base_url", "https://ollama.example/v1")
    monkeypatch.setattr(settings, "ollama_api_key", "test-bearer")

    modelo = load_chat_client("ollama:gpt-oss:20b")

    assert isinstance(modelo, EngineChatClient)
    assert modelo.native is True
    assert modelo.settings.base_url == "https://ollama.example/v1"
    assert modelo.settings.api_key == "test-bearer"


def test_llamacpp_uses_the_native_local_chat_adapter(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend.engine_binding.llm import EngineChatClient
    from backend.settings import settings

    monkeypatch.setenv("LLAMACPP_MODE", "external")
    monkeypatch.setattr(settings, "llamacpp_base_url", "http://127.0.0.1:18080/v1")
    monkeypatch.setattr(settings, "llamacpp_api_key", None)

    model = load_chat_client("llamacpp:qwen2.5-0.5b-instruct-q2-k")

    assert isinstance(model, EngineChatClient)
    assert model.media_model_id == "llamacpp:qwen2.5-0.5b-instruct-q2-k"
    assert model.settings.base_url == "http://127.0.0.1:18080/v1"
