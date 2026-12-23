"""Limites de caminho e de mensagem de erro nas rotas sensíveis."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi import HTTPException, Request

from backend.integrations.http.handlers import gateway
from backend.auth.http.handlers import oauth
from backend.providers.http.handlers import provider_routing
from backend.files.http.handlers import workspaces
from backend.sandbox.policy import is_valid_host_pattern
from backend.files.workspace.workspace import workspace_registry

_RELEASES = "https://github.com/ggml-org/llama.cpp/releases/download/"


@pytest.mark.parametrize(
    "caminho",
    [
        "../../../../outro/projeto/releases/download/v1/llama.zip",
        "%2e%2e/%2e%2e/%2e%2e/%2e%2e/outro/projeto/releases/download/v1/llama.zip",
        "b1/./llama.zip",
        "b1/%2E%2E/llama.zip",
    ],
)
async def test_runtime_nao_sai_do_repositorio_oficial(caminho: str) -> None:
    pedido = provider_routing.LlamaCppInstallRequest(
        asset_url=_RELEASES + caminho, sha256="a" * 64
    )

    with pytest.raises(HTTPException) as erro:
        await provider_routing.install_llamacpp_runtime(pedido, None)

    assert erro.value.status_code == 400


@pytest.fixture
def projeto(tmp_path: Path) -> Generator[tuple[str, Path]]:
    raiz = tmp_path / "projeto"
    raiz.mkdir()
    (raiz / "importante.txt").write_text("conteúdo", encoding="utf-8")
    ws = workspace_registry.get_or_create(str(raiz))
    yield ws.id, raiz
    workspace_registry.delete(ws.id)


@pytest.mark.parametrize("caminho", ["", ".", "./", "sub/..", "RAIZ"])
async def test_apagar_nunca_remove_a_raiz_do_workspace(
    projeto: tuple[str, Path], caminho: str
) -> None:
    workspace_id, raiz = projeto
    alvo = str(raiz) if caminho == "RAIZ" else caminho

    resposta = await workspaces.delete_fs_node(workspace_id, alvo, permanent=True)

    assert resposta.status == "error"
    assert (raiz / "importante.txt").is_file()


@pytest.mark.parametrize("origem", ["", ".", "sub/.."])
async def test_mover_nunca_leva_a_raiz_do_workspace(
    projeto: tuple[str, Path], origem: str
) -> None:
    workspace_id, raiz = projeto

    resposta = await workspaces.move_fs_node(
        workspace_id,
        workspaces.MoveFsNodeRequest(from_path=origem, to_path="destino"),
    )

    assert resposta.status == "error"
    assert "raiz" in (resposta.message or "")
    assert (raiz / "importante.txt").is_file()


@pytest.mark.timeout(5)
def test_nome_de_host_hostil_e_recusado_depressa() -> None:
    entradas = (
        "a." + "a" * 100_000 + "!",
        "0" * 100_000,
        "0" + "-0-" * 20_000,
        "0-" + "0-" * 20_000,
    )
    assert all(not is_valid_host_pattern(host) for host in entradas)


@pytest.mark.parametrize(
    ("host", "valido"),
    [
        ("exemplo.com", True),
        ("*.sub.exemplo.com", True),
        ("a--b.io", True),
        ("-a.com", False),
        ("a-.com", False),
        ("semponto", False),
        ("a..com", False),
        ("a.com/caminho", False),
    ],
)
def test_formato_de_host_permitido(host: str, valido: bool) -> None:
    assert is_valid_host_pattern(host) is valido


def _pedido_autenticado() -> Request:
    pedido = Request({"type": "http", "headers": [], "state": {}})
    pedido.state.user = "u1"
    return pedido


async def test_falha_do_gateway_nao_expoe_o_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def sessao_quebrada() -> None:
        raise OSError("falha em https://gateway/health/token-secreto")

    monkeypatch.setattr(gateway, "services_enabled", lambda: True)
    monkeypatch.setattr(gateway, "_gateway_token", lambda: "token-secreto")
    monkeypatch.setattr(gateway.aiohttp, "ClientSession", sessao_quebrada)

    estado = await gateway.gateway_status(_pedido_autenticado())

    assert estado["state"] == "error"
    assert "token-secreto" not in str(estado)


async def test_falha_ao_verificar_chave_nao_devolve_a_excecao(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def quebra(_integracao: str, token: str) -> tuple[bool, str]:
        raise OSError(f"cabeçalho recusado: {token}")

    integracao = next(iter(oauth._REGISTRY_BY_ID.values()))
    monkeypatch.setenv(str(integracao["env_var"]), "chave-secreta")
    monkeypatch.setattr(oauth, "_verify_apikey", quebra)

    resposta = await oauth.verify_integration(
        _pedido_autenticado(), str(integracao["id"])
    )

    assert resposta["ok"] is False
    assert "chave-secreta" not in str(resposta)
