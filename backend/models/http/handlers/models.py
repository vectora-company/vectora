"""Catálogo de modelos e provedores configurados para o frontend.

Endpoint (exige auth via middleware):
    GET /models/providers — providers de LLM com credencial configurada +
    modelos dinâmicos registrados (provider routing — Ollama e OpenRouter).

O frontend usa isto para esconder do model selector os modelos cujo provider não
tem API key (ex.: sem chave OpenAI/Anthropic, GPT/Claude não aparecem) e para
mesclar os modelos Ollama/OpenRouter que o usuário registrou (backend/api/
handlers/provider_routing.py) no catálogo estático de deployment-config.ts.
"""

from __future__ import annotations

from pathlib import PurePosixPath

from fastapi import APIRouter

from backend.core.types.contracts import JsonObject, JsonValue
from backend.integrations.types.services import ModelEntry

router = APIRouter(prefix="/models", tags=["models"])


@router.get("/catalog")
async def get_model_catalog(
    capability: str | None = None, refresh: bool = False
) -> dict[str, list[str] | list[ModelEntry]]:
    """Catálogo multi-provider com capabilities e proveniência da detecção."""
    from backend.providers.model_catalog import (
        MODEL_CAPABILITIES,
        invalidate_model_catalog,
        list_model_catalog,
    )

    if refresh:
        invalidate_model_catalog()
    if capability and capability not in MODEL_CAPABILITIES:
        from fastapi import HTTPException

        raise HTTPException(status_code=422, detail="Capability desconhecida")
    models = await list_model_catalog()
    if capability:
        models = [item for item in models if capability in item["capabilities"]]
    return {"capabilities": list(MODEL_CAPABILITIES), "models": models}


@router.get("/providers")
async def get_configured_providers() -> JsonObject:
    """Providers de LLM com credencial configurada + modelos dinâmicos."""
    from backend.chat.http.handlers.chat import _model_supports_vision
    from backend.providers.http.handlers.provider_routing import (
        list_registered_llamacpp_models,
        list_registered_nine_router_models,
        list_registered_ollama_models,
        list_registered_openrouter_models,
        ollama_runtime_status,
    )
    from backend.settings import settings
    from backend.settings.settings import (
        AVAILABLE_MODELS,
        TOOL_CALLING_INCOMPATIBLE_MODELS,
    )

    dynamic_models: list[JsonValue] = []
    configured_providers = set(settings.configured_llm_providers())
    # O runtime gerenciado pode estar ativo mesmo sem uma URL persistida nas
    # settings (o wizard usa o endpoint local padrão). Nesse caso os modelos
    # registrados precisam continuar selecionáveis no seletor.
    ollama_ready = (await ollama_runtime_status()).reachable
    for provider, models in (
        ("ollama", await list_registered_ollama_models()),
        ("openrouter", await list_registered_openrouter_models()),
        ("nine_router", await list_registered_nine_router_models()),
        ("llamacpp", await list_registered_llamacpp_models()),
    ):
        for model in models:
            model_id = f"{provider}:{model.tag}"
            label = model.tag
            if provider == "llamacpp":
                # llama.cpp may expose the loaded GGUF path as its API model
                # ID. Keep that exact route in ``id`` for requests, while the
                # selector gets a readable filename without its directory or
                # artifact suffix.
                filename = PurePosixPath(model.tag.replace("\\", "/")).name
                label = (
                    filename[: -len(".gguf")]
                    if filename.lower().endswith(".gguf")
                    else filename
                )
            state = await _model_supports_vision(model_id)
            dynamic_models.append(
                {
                    "id": model_id,
                    "label": label,
                    "provider": provider,
                    "available": provider in configured_providers
                    or (provider == "ollama" and ollama_ready),
                    "image_capability": state.value,
                }
            )
    # O DMR anuncia modelos por HTTP e não usa o registry SQLite da Vectora.
    # Incluí-los aqui mantém o seletor coerente com o catálogo local.
    if "dmr" in configured_providers:
        from backend.providers.local.docker_model_runner import probe_dmr

        probe = await probe_dmr(settings.dmr_base_url)
        dmr = {"reachable": probe.reachable, "models": list(probe.models)}
        dmr_models = dmr["models"]
        # Keep the configured model selectable while Docker Model Runner is
        # temporarily unavailable (for example during Docker Desktop boot).
        # Readiness controls ``available``; it must not erase the user's
        # fallback configuration.
        configured_dmr_model = (settings.dmr_model or "").strip()
        if configured_dmr_model and configured_dmr_model not in dmr_models:
            dmr_models.append(configured_dmr_model)
        for tag in dmr_models if isinstance(dmr_models, list) else []:
            if isinstance(tag, str) and tag:
                model_id = f"dmr:{tag}"
                state = await _model_supports_vision(model_id)
                dynamic_models.append(
                    {
                        "id": model_id,
                        "label": tag,
                        "provider": "dmr",
                        "available": bool(dmr.get("reachable")),
                        "image_capability": state.value,
                    }
                )

    models: list[JsonValue] = []
    for provider, provider_models in AVAILABLE_MODELS.items():
        available = provider in settings.configured_llm_providers()
        for model in provider_models:
            state = await _model_supports_vision(f"{provider}:{model}")
            models.append(
                {
                    "id": f"{provider}:{model}",
                    "label": model,
                    "provider": provider,
                    "available": available,
                    "image_capability": state.value,
                }
            )
    return {
        "providers": [*settings.configured_llm_providers()],
        "models": models,
        "dynamic_models": dynamic_models,
        "tool_incompatible_models": [*sorted(TOOL_CALLING_INCOMPATIBLE_MODELS)],
    }
