"""The shared prompt contains only Vectora behavior and identity."""

from __future__ import annotations

from backend.services.agent_factory import _ORCHESTRATOR_PROMPT


def test_prompts_do_not_copy_codex_host_instructions() -> None:
    host_only_instructions = (
        "create_artifact",
        "write_todos",
        "search_sessions",
        "get_task_result",
        "allowed filesystem scope",
        "Plan tab",
    )

    assert not any(phrase in _ORCHESTRATOR_PROMPT for phrase in host_only_instructions)


def test_prompt_defines_model_authorship_without_guessing() -> None:
    prompt = _ORCHESTRATOR_PROMPT.casefold()

    assert "vectora não desenvolve nem é o modelo selecionado" in prompt
    assert "se ela não estiver disponível, diga isso em vez de adivinhar" in prompt
    assert "não crie objetivos que a pessoa usuária não pediu" not in prompt
