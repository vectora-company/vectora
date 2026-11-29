"""Leitura das transcrições do Claude Code e do Codex."""

from __future__ import annotations

import pytest

from backend.services.chat_transfer.parsers import (
    TranscriptError,
    parse_transcript,
)
from backend.vtypes.message import MessageRole, VMessage
from tests.chat_transfer_fixtures import (
    CLAUDE_ID,
    CODEX_ID,
    claude_transcript,
    codex_transcript,
    jsonl,
)


def _shape(messages: list[VMessage]) -> list[tuple[str, str, list[str]]]:
    return [(m.role.value, m.text(), [c.id for c in m.tool_calls]) for m in messages]


def test_claude_vira_conversa_sem_ruido_interno() -> None:
    conversa = parse_transcript("claude_code", claude_transcript())

    assert conversa.session_id == CLAUDE_ID
    assert conversa.title == "Corrigir o login"
    assert conversa.cwd == "/home/dev/projeto"
    assert conversa.created_at == "2026-11-01T10:00:00.000Z"
    assert _shape(conversa.messages)[:4] == [
        ("user", "corrija o login", []),
        ("assistant", "Vou olhar.", ["t1"]),
        ("tool", "auth.py", []),
        ("assistant", "Pronto.", ["t2"]),
    ]
    assert "segredo" not in "".join(m.text() for m in conversa.messages)


def test_chamada_sem_resposta_recebe_resultado_de_interrupcao() -> None:
    """Provedores recusam um histórico com chamada de ferramenta sem resultado."""
    conversa = parse_transcript("claude_code", claude_transcript())

    chamada, resultado = conversa.messages[-2:]
    assert [c.id for c in chamada.tool_calls] == ["t2"]
    assert resultado.role is MessageRole.TOOL
    assert resultado.tool_call_id == "t2"
    assert resultado.is_error


def test_codex_agrupa_chamadas_e_descarta_contexto_injetado() -> None:
    conversa = parse_transcript("codex", codex_transcript())

    assert conversa.session_id == CODEX_ID
    assert conversa.title == "rode os testes"
    assert _shape(conversa.messages) == [
        ("user", "rode os testes", []),
        ("assistant", "", ["c1", "c2"]),
        ("tool", "2 passed", []),
        ("tool", "ok", []),
        ("assistant", "Tudo passou.", []),
    ]
    assert conversa.messages[1].tool_calls[0].args == {"cmd": "pytest"}
    assert conversa.messages[1].tool_calls[1].args == {"input": "*** Begin Patch"}


def test_resultado_enorme_e_cortado() -> None:
    texto = jsonl(
        [
            {"type": "session_meta", "payload": {"id": "s"}},
            {
                "type": "response_item",
                "payload": {"type": "message", "role": "user", "content": "leia"},
            },
            {
                "type": "response_item",
                "payload": {
                    "type": "function_call",
                    "call_id": "c",
                    "name": "x",
                    "arguments": "{}",
                },
            },
            {
                "type": "response_item",
                "payload": {
                    "type": "function_call_output",
                    "call_id": "c",
                    "output": "a" * 100_000,
                },
            },
        ]
    )

    resultado = parse_transcript("codex", texto).messages[-1].text()

    assert len(resultado) < 21_000
    assert resultado.endswith("[truncado na importação]")


@pytest.mark.parametrize("texto", ["", "não é json\n", '{"type": "mode"}\n'])
def test_arquivo_sem_conversa_e_recusado(texto: str) -> None:
    with pytest.raises(TranscriptError):
        parse_transcript("claude_code", texto)


def test_linha_corrompida_nao_perde_o_resto() -> None:
    conversa = parse_transcript("codex", "{quebrada\n" + codex_transcript())

    assert conversa.messages[0].text() == "rode os testes"
