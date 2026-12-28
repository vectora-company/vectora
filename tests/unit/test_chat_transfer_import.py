"""Importação: descoberta local, persistência e rotas."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.middleware.base import RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response

from backend.conversations.http.handlers import chat_transfer, threads
from backend.conversations.transfer.discovery import list_local_sessions
from backend.conversations.transfer.importer import store_conversation
from backend.conversations.transfer.parsers import parse_transcript
from backend.storage.persistence.native.session_store import SessionStore
from tests.chat_transfer_fixtures import (
    CLAUDE_ID,
    CODEX_ID,
    claude_transcript,
    codex_transcript,
    write_claude,
    write_codex,
)


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / ".claude"))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / ".codex"))
    return tmp_path


@pytest.fixture
async def store(tmp_path: Path) -> AsyncIterator[SessionStore]:
    from backend.storage.sqlite.pool import AsyncConnectionPool

    pool = AsyncConnectionPool(tmp_path / "sessions.db")
    session_store = SessionStore(pool)
    await session_store.setup()
    yield session_store
    await pool.close()


def test_descoberta_lista_as_sessoes_dos_dois_agentes(home: Path) -> None:
    write_claude(home)
    write_codex(home)

    (claude,) = list_local_sessions("claude_code")
    (codex,) = list_local_sessions("codex")

    assert (claude.session_id, claude.title) == (CLAUDE_ID, "Corrigir o login")
    assert (codex.session_id, codex.title) == (CODEX_ID, "Rodar testes")


def test_sem_pastas_dos_agentes_a_lista_e_vazia(home: Path) -> None:
    assert list_local_sessions("claude_code") == []
    assert list_local_sessions("codex") == []


def test_importacao_materializa_workspace_da_sessao(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend.files.workspace.workspace import workspace_registry

    project = tmp_path / "projeto"
    project.mkdir()
    monkeypatch.setattr(workspace_registry, "_workspaces", {})
    monkeypatch.setattr(workspace_registry, "_load", lambda: None)
    monkeypatch.setattr(workspace_registry, "_save", lambda: None)

    workspace_id = chat_transfer._workspace_for(str(project))

    assert workspace_id is not None
    workspace = workspace_registry.get(workspace_id)
    assert workspace is not None
    assert Path(workspace.cwd) == project.resolve()


def test_importacao_preserva_workspace_de_volume_nao_montado(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend.files.workspace.workspace import workspace_registry

    monkeypatch.setattr(workspace_registry, "_workspaces", {})
    monkeypatch.setattr(workspace_registry, "_load", lambda: None)
    monkeypatch.setattr(workspace_registry, "_save", lambda: None)
    missing_project = tmp_path / "volume-removivel" / "arch"

    workspace_id = chat_transfer._workspace_for(str(missing_project))

    assert workspace_id is not None
    assert workspace_registry.get(workspace_id) is not None


def test_link_para_fora_da_pasta_do_agente_e_ignorado(home: Path) -> None:
    fora = home / "fora.jsonl"
    fora.write_text(claude_transcript(), encoding="utf-8")
    projeto = home / ".claude" / "projects" / "p"
    projeto.mkdir(parents=True)
    (projeto / "link.jsonl").symlink_to(fora)

    assert list_local_sessions("claude_code") == []


async def test_conversa_importada_volta_inteira_do_historico(
    store: SessionStore,
) -> None:
    conversa = parse_transcript("codex", codex_transcript())

    thread_id, criada = await store_conversation(store, conversa, user_id="u1")
    historico = await store.get_history(thread_id)

    assert criada
    assert [m.text() for m in historico] == [m.text() for m in conversa.messages]
    assert [c.id for c in historico[1].tool_calls] == ["c1", "c2"]


async def test_reimportar_nao_duplica_nem_mistura_usuarios(store: SessionStore) -> None:
    conversa = parse_transcript("codex", codex_transcript())

    primeira = await store_conversation(store, conversa, user_id="u1")
    segunda = await store_conversation(store, conversa, user_id="u1")
    reimportada = await store_conversation(store, conversa, user_id="u1", reimport=True)
    outra = await store_conversation(store, conversa, user_id="u2")

    assert segunda == (primeira[0], False)
    assert reimportada == (primeira[0], True)
    assert outra[0] != primeira[0] and outra[1]
    assert len(await store.get_history(primeira[0])) == len(conversa.messages)


async def test_falha_no_meio_desfaz_a_importacao(
    store: SessionStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    conversa = parse_transcript("codex", codex_transcript())

    async def quebra(thread_id: str, *_args: str, **_kwargs: int) -> int:
        raise RuntimeError("disco cheio")

    monkeypatch.setattr(store, "append_message", quebra)

    with pytest.raises(RuntimeError):
        await store_conversation(store, conversa, user_id="u1")

    assert await store.list_all_sessions() == []


@pytest.fixture
def client(home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    from backend.storage.sqlite.pool import AsyncConnectionPool

    session_store = SessionStore(AsyncConnectionPool(tmp_path / "api.db"))
    registered: dict[str, str] = {}

    async def get_store() -> SessionStore:
        await session_store.setup()
        return session_store

    async def upsert(
        thread_id: str, title: str, workspace_id: str | None = None, mode: str = ""
    ) -> None:
        registered[thread_id] = title

    monkeypatch.setattr(threads, "_get_session_store", get_store)
    monkeypatch.setattr(threads, "_upsert_session", upsert)
    monkeypatch.setattr(threads, "_set_message_count", lambda *_a: _nothing())
    app = FastAPI()
    app.include_router(chat_transfer.router)
    return TestClient(app)


async def _nothing() -> None:
    return None


def test_rota_lista_importa_e_marca_como_importada(
    client: TestClient, home: Path
) -> None:
    write_claude(home)
    pedido = {"sessions": [{"source": "claude_code", "session_id": CLAUDE_ID}]}

    antes = client.get("/chat-transfer/sessions").json()["sessions"]
    resposta = client.post("/chat-transfer/import", json=pedido).json()
    depois = client.get("/chat-transfer/sessions").json()["sessions"]

    assert [s["imported"] for s in antes] == [False]
    assert resposta["results"][0]["status"] == "imported"
    assert [s["imported"] for s in depois] == [True]
    assert (
        client.post("/chat-transfer/import", json=pedido).json()["results"][0]["status"]
        == "already_imported"
    )


def test_rota_informa_sessao_inexistente(client: TestClient) -> None:
    pedido = {"sessions": [{"source": "codex", "session_id": "../../etc/passwd"}]}

    resposta = client.post("/chat-transfer/import", json=pedido).json()

    assert resposta["results"][0]["status"] == "failed"


def test_rota_importa_arquivo_enviado_e_recusa_lixo(client: TestClient) -> None:
    bom = client.post(
        "/chat-transfer/upload", json={"source": "codex", "content": codex_transcript()}
    )
    ruim = client.post(
        "/chat-transfer/upload", json={"source": "codex", "content": "lixo"}
    )

    assert bom.json()["status"] == "imported"
    assert ruim.status_code == 422


def test_usuario_sem_papel_de_administrador_nao_le_o_disco_do_servidor(
    client: TestClient,
) -> None:
    from types import SimpleNamespace

    from starlette.requests import Request

    app = client.app
    assert isinstance(app, FastAPI)

    @app.middleware("http")
    async def autentica(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        request.state.user = SimpleNamespace(id="u9", role="user")
        return await call_next(request)

    resposta = TestClient(app).get("/chat-transfer/sessions")

    assert resposta.status_code == 403


def test_sessao_maior_que_o_limite_de_envio_e_importada_do_disco(
    client: TestClient, home: Path
) -> None:
    """Sessões longas passam de centenas de megabytes e são lidas linha a linha."""
    arquivo = write_claude(home)
    ruido = '{"type": "mode", "pad": "' + "x" * (1024 * 1024) + '"}\n'
    with arquivo.open("a", encoding="utf-8") as stream:
        for _ in range(65):
            stream.write(ruido)
    pedido = {"sessions": [{"source": "claude_code", "session_id": CLAUDE_ID}]}

    resposta = client.post("/chat-transfer/import", json=pedido).json()

    assert resposta["results"][0]["status"] == "imported"
