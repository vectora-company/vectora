"""Exercita o dispatcher nativo nas rotas reais das Workbenches.

Os testes desta classe são deliberadamente ``live``: fazem HTTP contra o
GitHub e criam um subprocesso shell real. Eles não substituem o teste de
Electron/CDP, mas garantem que o caminho usado pelo agente (``ToolSpec`` e
``ainvoke``) não está quebrado antes de chegar à Workbench visual.
"""

from __future__ import annotations

import json
import os

import pytest

from backend.tools.context import ToolContext

# O mesmo bootstrap usado pelo NativeAgent: resolve os módulos de tools e
# popula o registry antes de qualquer invocação.
from backend.tools.nodes import tools as _native_tool_catalog
from backend.tools.registry import TOOL_REGISTRY, ToolSpec
from tests.live_github import live_pull_request_target

pytestmark = [pytest.mark.live, pytest.mark.asyncio]


def _spec(name: str) -> ToolSpec:
    spec = TOOL_REGISTRY.get(name)
    assert spec is not None, f"tool {name!r} não foi registrada"
    return spec


async def test_agent_dispatches_public_github_without_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A mesma chamada que o LLM faria lê um PR público sem credencial."""
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("GH_TOKEN", raising=False)
    result = await _spec("github_fetch_pr_diff").ainvoke(
        {"owner": "vectora-workspace-ai", "repo": "vectora", "pr_number": 146},
        ToolContext(user_id="live-anonymous"),
    )
    payload = json.loads(result)
    if payload.get("rate_limited") is True:
        pytest.skip("GitHub limitou a API pública anônima deste runner")
    assert payload["status"] == "ok"
    assert "diff --git" in payload["diff"]


async def test_agent_dispatches_authenticated_github_with_token() -> None:
    """A mesma rota usa o token do Actions no PR do repositório atual.

    O job autenticado do workflow fornece ``GITHUB_TOKEN``. Falhar quando a
    variável não existe é intencional: este caso não pode virar um ``skip``
    silencioso e dar falsa confiança sobre o caminho autenticado.
    """
    token = os.getenv("VECTORA_LIVE_GITHUB_TOKEN") or os.getenv("GITHUB_TOKEN")
    if not token:
        pytest.fail("teste autenticado exige VECTORA_LIVE_GITHUB_TOKEN ou GITHUB_TOKEN")
    owner, repo, pr_number = live_pull_request_target()
    result = await _spec("github_fetch_pr_diff").ainvoke(
        {"owner": owner, "repo": repo, "pr_number": pr_number},
        ToolContext(
            user_id="live-authenticated",
            _extra={"allow_global_credentials": True},
        ),
    )
    payload = json.loads(result)
    assert payload["status"] == "ok"
    assert "diff --git" in payload["diff"]


async def test_agent_dispatches_real_terminal_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A rota shell do agente executa um comando não interativo real.

    Este contrato testa o dispatcher de ferramenta e o subprocesso do shell;
    o isolamento real do bwrap tem seus próprios testes de integração. Fixar a
    política aqui evita acoplar este teste à capacidade de namespaces do runner.
    """
    from backend.sandbox.policy import DISABLED_POLICY
    from backend.workbenches.files.tools import fs as fs_tools

    monkeypatch.setattr(fs_tools, "resolve_policy", lambda _root: DISABLED_POLICY)
    command = "python -c \"print('vectora-live-tool-contract')\""
    result = await _spec("terminal").ainvoke(
        {"command": command},
        ToolContext(
            user_id="local",
            thread_id="live-tool-contract",
            permission_mode="bypass",
        ),
    )
    assert "vectora-live-tool-contract" in result


async def test_agent_dispatches_public_web_fetch_without_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A página pública do GitHub funciona sem token no dispatcher nativo."""
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    result = await _spec("fetch_url").ainvoke(
        {"url": "https://github.com/vectora-workspace-ai/vectora"},
        ToolContext(user_id="live-anonymous"),
    )
    assert not result.startswith("Error:")
    assert "vectora" in result.lower()
