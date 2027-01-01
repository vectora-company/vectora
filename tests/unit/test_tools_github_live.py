"""Contratos reais de acesso ao GitHub com e sem credenciais.

Estes testes não usam mocks. Ficam fora da suíte padrão por causa do marker
``live`` e validam leitura pública sem token, leitura autenticada usando a
integração salva na Vectora e o CLI real do workspace.
"""

from __future__ import annotations

import os

import pytest

from backend.integrations.gh.tools.gh import gh_pr_view
from backend.integrations.github.tools.github import github_fetch_pr_diff
from backend.tools.context import ToolContext
from backend.tools.web import fetch_url
from tests.live_github import live_pull_request_target

pytestmark = [pytest.mark.live, pytest.mark.asyncio]


def _live_token() -> str:
    """Token fornecido somente pelo executor live; nunca lê arquivo ou imprime."""
    return (
        os.environ.get("VECTORA_LIVE_GITHUB_TOKEN", "").strip()
        or os.environ.get("GITHUB_TOKEN", "").strip()
    )


async def test_github_rest_pr_publico_sem_login_real(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A API REST deve ler o diff público sem GITHUB_TOKEN."""
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    result = await github_fetch_pr_diff(
        owner="vectora-workspace-ai", repo="vectora", pr_number=146
    )
    if '"error": "GitHub API respondeu 403' in result:
        pytest.skip("GitHub API rate limit sem autenticação atingido no runner")
    assert '"status": "ok"' in result
    assert "diff --git" in result


async def test_github_rest_pr_com_token_real(monkeypatch: pytest.MonkeyPatch) -> None:
    """A API REST autentica a leitura de um PR pequeno no repositório atual."""
    token = _live_token()
    if not token:
        pytest.skip("defina VECTORA_LIVE_GITHUB_TOKEN para o teste autenticado")
    monkeypatch.setenv("GITHUB_TOKEN", token)
    owner, repo, pr_number = live_pull_request_target()
    result = await github_fetch_pr_diff(
        owner=owner,
        repo=repo,
        pr_number=pr_number,
    )
    assert '"status": "ok"' in result
    assert "diff --git" in result


async def test_github_fetch_url_publico_sem_login_real(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A rota web deve ler a issue pública sem token ou sessão GitHub."""
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    result = await fetch_url(
        url="https://github.com/vectora-workspace-ai/vectora/issues/146"
    )
    assert result.strip()
    assert not result.startswith("Error:")
    assert "vectora" in result.lower()


@pytest.mark.parametrize(
    ("repo_url", "marker"),
    [
        ("https://github.com/octocat/Hello-World", "hello-world"),
    ],
)
async def test_github_fetch_url_repos_publicos_sem_token_real(
    monkeypatch: pytest.MonkeyPatch, repo_url: str, marker: str
) -> None:
    """Repositórios públicos da organização e externos não exigem login."""
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    result = await fetch_url(url=repo_url)
    assert result.strip()
    assert not result.startswith("Error:")
    assert marker in result.lower()


async def test_github_fetch_url_com_token_real(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """O caminho web também envia o token autenticado sem expô-lo."""
    token = _live_token()
    if not token:
        pytest.skip("defina VECTORA_LIVE_GITHUB_TOKEN para o teste autenticado")
    monkeypatch.setenv("GITHUB_TOKEN", token)
    result = await fetch_url(
        url="https://github.com/vectora-workspace-ai/vectora/issues/146",
    )
    assert result.strip()
    assert not result.startswith("Error:")
    assert "vectora" in result.lower()


async def test_github_cli_pr_view_real_com_sessao_do_terminal() -> None:
    """O caminho `gh` usa a sessão real já autenticada do terminal."""
    _, _, pr_number = live_pull_request_target()
    result = await gh_pr_view(
        # The terminal/Actions session is the credential source for this
        # contract.  Na Vectora user override is supplied, so the tool may
        # use the native gh session (or GH_TOKEN in CI).
        ctx=ToolContext(workspace_id=""),
        pr_number=pr_number,
        workspace_id=None,
    )
    assert '"status": "ok"' in result
    assert f'"number": {pr_number}' in result
