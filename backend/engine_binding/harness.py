"""Decisão, mídia, skills, OAuth e máquina de estados via Engine.

Execução de tools, aprovação humana, sandbox e scheduling continuam no
host. Policy da Engine entra em modo sombra: compara e registra
divergência sem bloquear, até todas as tools estarem classificadas.
"""

from __future__ import annotations

import logging
from typing import Any

from backend.engine_binding.core import (
    ProviderSettings,
    assert_engine_contracts,
    engine_module,
)

logger = logging.getLogger(__name__)


class EngineHarness:
    """Fachada sobre decisão, mídia e estados do binding."""

    def __init__(self) -> None:
        assert_engine_contracts()

    async def decide_local(
        self, settings: ProviderSettings, request: dict[str, Any]
    ) -> dict[str, Any]:
        """Decisão local Laya/llama-server; governança continua no host."""
        return await engine_module().laya_decide(settings.to_engine(), request)

    async def decision_evaluate(
        self, config: dict[str, Any], purpose: str, request: dict[str, Any]
    ) -> dict[str, Any]:
        return await engine_module().decision_evaluate(config, purpose, request)

    async def generate_image(
        self, settings: ProviderSettings, request: dict[str, Any]
    ) -> dict[str, Any]:
        return await engine_module().generate_image(settings.to_engine(), request)

    async def transcribe(
        self,
        settings: ProviderSettings,
        request: dict[str, Any],
        *,
        media_context: Any = None,
    ) -> dict[str, Any]:
        return await engine_module().transcribe_ephemeral(
            settings.to_engine(), request, media_context=media_context
        )

    async def prepare_chat_content(
        self,
        provider: str,
        model: str,
        parts: list[dict[str, Any]],
        media_context: Any,
    ) -> dict[str, Any]:
        return await engine_module().prepare_chat_content(
            provider, model, parts, media_context
        )

    def import_skill_markdown(self, markdown: str) -> dict[str, Any]:
        return engine_module().import_skill_markdown(markdown)

    def validate_installed_skills(
        self, candidates: dict[str, tuple[str, dict[str, str]]]
    ) -> list[str]:
        return engine_module().validate_installed_skills(candidates)

    def oauth_states(self) -> Any:
        """Estados OAuth com PKCE; broker, refresh e cofre ficam no host."""
        return engine_module().OAuthStates()

    def import_oauth_variables(
        self, token_variable: str, variables: dict[str, str]
    ) -> dict[str, Any] | None:
        return engine_module().import_vectora_oauth_variables(
            token_variable, variables
        )

    async def services_catalog(
        self, config: dict[str, Any], operation: dict[str, Any]
    ) -> Any:
        return await engine_module().services_catalog(config, operation)

    # Loop e policy ---------------------------------------------------------
    def start_loop(
        self, run_id: str, turn_id: str, settings: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        return engine_module().start_model_tool_loop(run_id, turn_id, settings)

    def accept_model_turn(
        self,
        state: dict[str, Any],
        completion: dict[str, Any],
        dispatch: dict[str, Any],
    ) -> dict[str, Any]:
        return engine_module().accept_model_turn(state, completion, dispatch)

    def submit_tool_result(
        self, state: dict[str, Any], result: dict[str, Any]
    ) -> dict[str, Any]:
        return engine_module().submit_tool_result(state, result)

    def recover_loop(self, state: dict[str, Any]) -> dict[str, Any]:
        """Recuperação nunca repete efeito externo sem reconciliação."""
        return engine_module().recover_model_tool_loop(state)

    def policy_shadow(
        self,
        *,
        lifecycle: dict[str, Any],
        completion: dict[str, Any],
        contracts: list[dict[str, Any]],
        snapshot: dict[str, Any],
        host_allowed: bool,
    ) -> dict[str, Any] | None:
        """Compara a decisão da Engine com a do host sem bloquear.

        Devolve a decisão da Engine e registra divergência. Erro de
        classificação vira divergência registrada, nunca bloqueio.
        """
        try:
            decision = engine_module().authorize_tool_dispatch(
                lifecycle, completion, contracts, snapshot
            )
        except Exception:
            logger.warning(
                "engine policy shadow: dispatch não classificável", exc_info=True
            )
            return None
        engine_allowed = bool(decision.get("allowed", decision.get("authorized")))
        if engine_allowed != host_allowed:
            logger.warning(
                "engine policy shadow: divergência host=%s engine=%s",
                host_allowed,
                engine_allowed,
            )
        return decision
