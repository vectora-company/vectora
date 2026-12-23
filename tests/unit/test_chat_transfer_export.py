"""Exportação de conversas para o formato de cada agente."""

from __future__ import annotations

import json
import uuid

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from backend.conversations.http.handlers import chat_transfer, threads
from backend.conversations.transfer.exporters import export_conversation
from backend.conversations.transfer.model import Conversation, TransferSource
from backend.conversations.transfer.parsers import parse_transcript
from backend.conversations.types.message import VMessage
from tests.chat_transfer_fixtures import codex_transcript


def _conversation() -> Conversation:
    conversa = parse_transcript("codex", codex_transcript())
    conversa.session_id = "thread-curto"
    return conversa


def _shape(messages: list[VMessage]) -> list[tuple[str, str, list[str], str | None]]:
    return [
        (m.role.value, m.text(), [c.id for c in m.tool_calls], m.tool_call_id)
        for m in messages
    ]


@pytest.mark.parametrize("destino", ["claude_code", "codex"])
def test_o_arquivo_exportado_volta_igual(destino: TransferSource) -> None:
    original = _conversation()

    arquivo = export_conversation(original, destino)
    volta = parse_transcript(destino, arquivo.content)

    assert _shape(volta.messages) == _shape(original.messages)
    assert volta.messages[1].tool_calls[0].args == {"cmd": "pytest"}
    assert volta.cwd == "/home/dev/projeto"
    assert uuid.UUID(volta.session_id)
    assert volta.session_id in arquivo.filename


def test_claude_encadeia_os_registros() -> None:
    linhas = export_conversation(_conversation(), "claude_code").content.splitlines()
    registros = [r for r in map(json.loads, linhas) if "uuid" in r]

    assert registros[0]["parentUuid"] is None
    assert [r["parentUuid"] for r in registros[1:]] == [
        r["uuid"] for r in registros[:-1]
    ]


def test_exportar_de_novo_gera_o_mesmo_identificador() -> None:
    primeiro = export_conversation(_conversation(), "codex")

    assert (
        export_conversation(_conversation(), "codex").filename.split("-")[-1]
        == (primeiro.filename.split("-")[-1])
    )


def test_markdown_e_legivel_e_cerca_o_conteudo() -> None:
    conversa = _conversation()
    conversa.messages[2].content[0].text = "saída com ``` dentro"

    arquivo = export_conversation(conversa, "markdown")

    assert arquivo.filename.endswith(".md")
    assert "# rode os testes" in arquivo.content
    assert "````" in arquivo.content


def _client(monkeypatch: pytest.MonkeyPatch, *, dono: bool) -> TestClient:
    async def owns(thread_id: str, *_args: str, **_kwargs: bool) -> None:
        if not dono:
            raise HTTPException(status_code=404, detail="não encontrada")

    async def load(thread_id: str) -> Conversation:
        return _conversation()

    monkeypatch.setattr(threads, "_assert_owns_thread", owns)
    monkeypatch.setattr(chat_transfer, "load_thread_conversation", load)
    app = FastAPI()
    app.include_router(chat_transfer.router)
    return TestClient(app)


def test_rota_entrega_o_arquivo_para_download(monkeypatch: pytest.MonkeyPatch) -> None:
    resposta = _client(monkeypatch, dono=True).get(
        "/chat-transfer/export/abc?format=markdown"
    )

    assert resposta.status_code == 200
    assert "attachment; filename=" in resposta.headers["content-disposition"]


def test_rota_nao_exporta_conversa_de_outro_usuario(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    resposta = _client(monkeypatch, dono=False).get(
        "/chat-transfer/export/abc?format=codex"
    )

    assert resposta.status_code == 404
