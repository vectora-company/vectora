"""Memórias persistidas só chegam ao modelo por ferramentas explícitas."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.memory.http.handlers import memory as memory_api
from backend.storage.persistence.native.store import VectoraStore
from backend.chat.context.context_planner import ContextPlanner
from backend.tools.context import ToolContext
from backend.memory.tools.memory import get_memory, save_memory
from backend.conversations.types.message import MessageRole, text_message


@pytest.fixture
async def store(tmp_path: Path) -> AsyncIterator[VectoraStore]:
    from backend.storage.sqlite.pool import AsyncConnectionPool

    pool = AsyncConnectionPool(tmp_path / "store.db")
    native = VectoraStore(pool)
    await native.setup()
    yield native
    await pool.close()


def _ctx(store: VectoraStore, workspace: str = "ws-1") -> ToolContext:
    return ToolContext(user_id="u1", workspace_id=workspace, store=store)


async def test_memoria_salva_nao_e_injetada_no_historico_automaticamente(
    store: VectoraStore,
) -> None:
    context = _ctx(store)
    await save_memory(context, "build", "Compile com scons")

    planned = ContextPlanner().plan_context(
        [text_message(MessageRole.USER, "oi")], max_tokens=100_000
    )

    assert [message.text() for message in planned.messages] == ["oi"]


async def test_memoria_salva_continua_disponivel_por_ferramenta_explicita(
    store: VectoraStore,
) -> None:
    context = _ctx(store)
    await save_memory(context, "build", "Compile com scons")

    result = await get_memory(context, key="build")

    assert "Compile com scons" in result


def test_memoria_criada_pelo_usuario_no_painel_permanece_persistida(
    store: VectoraStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def get_store() -> VectoraStore:
        return store

    monkeypatch.setattr(memory_api, "_store", get_store)
    app = FastAPI()
    app.include_router(memory_api.router)
    client = TestClient(app)

    client.post(
        "/memory",
        json={
            "key": "idioma",
            "content": "Responda em português",
            "metadata": {"trust_level": "untrusted"},
        },
    )
    created = client.get("/memory/idioma").json()
    client.put("/memory/idioma", json={"content": "Responda em inglês", "metadata": {}})
    updated = client.get("/memory/idioma").json()

    assert created["metadata"]["trust_level"] == "trusted"
    assert updated["metadata"]["trust_level"] == "trusted"
