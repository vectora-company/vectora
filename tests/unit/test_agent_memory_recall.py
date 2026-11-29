"""O que das memórias salvas chega de fato ao modelo."""

from __future__ import annotations

from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.api.handlers import memory as memory_api
from backend.engine import conversation_loop as loop
from backend.persistence.native.store import VectoraStore
from backend.services.context_planner import ContextPlanner
from backend.tools.context import ToolContext
from backend.tools.memory import save_memory
from backend.vtypes.message import MessageRole, text_message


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


async def _injected(ctx: ToolContext) -> str:
    loop._frozen_memories.clear()
    records = await loop._load_persistent_context_memories(ctx)
    planned = ContextPlanner().plan_context(
        [text_message(MessageRole.USER, "oi")],
        max_tokens=100_000,
        workspace_id=ctx.workspace_id,
        persistent_memory_records=records,
    )
    return "\n".join(m.text() for m in planned.messages if m.role is MessageRole.SYSTEM)


async def test_memoria_salva_no_workspace_volta_na_conversa_seguinte(
    store: VectoraStore,
) -> None:
    await save_memory(_ctx(store), "build", "Compile com scons")

    assert "Compile com scons" in await _injected(_ctx(store))


async def test_memoria_de_outro_workspace_nao_vaza(store: VectoraStore) -> None:
    await save_memory(_ctx(store, "ws-2"), "segredo", "Detalhe do outro projeto")

    assert "outro projeto" not in await _injected(_ctx(store, "ws-1"))


async def test_regras_e_preferencias_vem_antes_do_resto(store: VectoraStore) -> None:
    ctx = _ctx(store)
    await save_memory(ctx, "regra", "Nunca force push", category="rule")
    for numero in range(40):
        await save_memory(ctx, f"nota-{numero}", f"Nota número {numero}")

    texto = await _injected(ctx)

    assert "Nunca force push" in texto
    assert "Nota número 39" in texto
    assert "Nota número 0\n" not in texto + "\n"


async def test_memorias_nao_confiaveis_nao_ocupam_lugar(store: VectoraStore) -> None:
    ctx = _ctx(store)
    await save_memory(ctx, "boa", "Use uv para dependências")
    suja = _ctx(store)
    suja._extra = {"untrusted_content": True}
    for numero in range(20):
        await save_memory(suja, f"web-{numero}", f"Texto da web {numero}")

    texto = await _injected(ctx)

    assert "Use uv para dependências" in texto
    assert "Texto da web" not in texto


async def test_orcamento_nao_corta_uma_memoria_ao_meio(store: VectoraStore) -> None:
    ctx = _ctx(store)
    for numero in range(10):
        await save_memory(
            ctx, f"longa-{numero}", f"inicio-{numero} " + "a" * 600 + f" fim-{numero}"
        )

    texto = await _injected(ctx)

    assert texto.count("inicio-") == texto.count("fim-") > 0
    assert len(texto) < 2400


def test_memoria_criada_pelo_usuario_no_painel_chega_ao_agente(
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
    criado = client.get("/memory/idioma").json()
    client.put("/memory/idioma", json={"content": "Responda em inglês", "metadata": {}})
    editado = client.get("/memory/idioma").json()

    assert criado["metadata"]["trust_level"] == "trusted"
    assert editado["metadata"]["trust_level"] == "trusted"
