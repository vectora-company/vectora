"""Storage, ledger, fila, KV, pubsub e vetores executados pela Engine.

Arquivo SQLite da Engine é sempre dedicado, nunca o banco de produto.
Coleções vetoriais da Engine são novas, com escopo explícito; schema de
produto, busca textual e manutenção continuam no cliente atual.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from backend.engine_binding.core import assert_engine_contracts, engine_module

NAMESPACE = "vectora-engine-v1"


def engine_db_path(data_dir: str | Path) -> Path:
    """Caminho dedicado do SQLite da Engine dentro do diretório de dados."""
    return Path(data_dir) / "engine.db"


class EngineStorage:
    """Fachada tipada sobre as operações de storage do binding."""

    def __init__(self, *, db_path: str | Path, config: dict[str, Any]) -> None:
        assert_engine_contracts()
        self.db_path = str(db_path)
        self.config = config

    # KV -----------------------------------------------------------------
    async def kv_put(self, key: str, value: Any, ttl_seconds: int | None = None) -> None:
        await engine_module().kv_store_put(
            self.config, f"{NAMESPACE}:{key}", value, ttl_seconds
        )

    async def kv_get(self, key: str) -> Any:
        return await engine_module().kv_store_get(self.config, f"{NAMESPACE}:{key}")

    async def kv_delete(self, key: str) -> None:
        await engine_module().kv_store_delete(self.config, f"{NAMESPACE}:{key}")

    async def kv_list_keys(self, prefix: str = "") -> list[str]:
        keys = await engine_module().kv_store_list_keys(
            self.config, f"{NAMESPACE}:{prefix}"
        )
        return [key.removeprefix(f"{NAMESPACE}:") for key in keys]

    # Fila e pubsub --------------------------------------------------------
    async def queue_enqueue(self, payload: bytes) -> str:
        return await engine_module().queue_enqueue(self.config, payload)

    async def queue_receive(
        self, consumer: str, group: str, timeout_ms: int = 30_000
    ) -> dict[str, Any] | None:
        return await engine_module().queue_receive(
            self.config, consumer, group, timeout_ms
        )

    async def queue_ack(self, delivery_id: str) -> None:
        await engine_module().queue_ack(delivery_id)

    async def queue_nack(self, delivery_id: str, delay_ms: int = 0) -> None:
        await engine_module().queue_nack(delivery_id, delay_ms)

    async def pubsub_publish(self, topic: str, payload: bytes) -> None:
        await engine_module().pubsub_publish(
            self.config, f"{NAMESPACE}:{topic}", payload
        )

    async def pubsub_subscribe(self, topic: str) -> str:
        return await engine_module().pubsub_subscribe(
            self.config, f"{NAMESPACE}:{topic}"
        )

    # Vetores em coleções novas -------------------------------------------
    async def vector_upsert(
        self, collection: str, record: dict[str, Any]
    ) -> None:
        await engine_module().vector_store_upsert(
            self.config, f"{NAMESPACE}-{collection}", record
        )

    async def vector_search(
        self, collection: str, scope: str, vector: list[float], limit: int = 10
    ) -> list[dict[str, Any]]:
        return await engine_module().vector_store_search(
            self.config, f"{NAMESPACE}-{collection}", scope, vector, limit
        )

    async def vector_delete(self, collection: str, scope: str, record_id: int) -> None:
        await engine_module().vector_store_delete(
            self.config, f"{NAMESPACE}-{collection}", scope, record_id
        )

    # Ledger, runs, conversa e backup no arquivo dedicado ------------------
    async def ledger_append(self, event: dict[str, Any]) -> dict[str, Any]:
        return await engine_module().sqlite_ledger_append(self.db_path, event)

    async def ledger_read(self, scope: str, stream: str) -> list[dict[str, Any]]:
        return await engine_module().sqlite_ledger_read(self.db_path, scope, stream)

    async def checkpoint_save(self, checkpoint: dict[str, Any]) -> dict[str, Any]:
        return await engine_module().sqlite_save_checkpoint(self.db_path, checkpoint)

    async def checkpoint_latest(
        self, scope: str, aggregate: str
    ) -> dict[str, Any] | None:
        return await engine_module().sqlite_latest_checkpoint(
            self.db_path, scope, aggregate
        )

    async def conversation_append(self, event: dict[str, Any]) -> dict[str, Any]:
        return await engine_module().sqlite_conversation_append_event(
            self.db_path, event
        )

    async def conversation_history(
        self, scope: str, conversation_id: str, limit: int = 100
    ) -> dict[str, Any]:
        return await engine_module().sqlite_conversation_history(
            self.db_path, scope, conversation_id, limit=limit
        )

    async def backup_online(self, destination: str | Path) -> dict[str, Any]:
        return await engine_module().sqlite_ledger_backup_online(
            self.db_path, str(destination)
        )

    async def backup_verify(self, path: str | Path) -> dict[str, Any]:
        return await engine_module().sqlite_ledger_verify_backup(str(path))

    def capabilities(self, selection: dict[str, Any]) -> dict[str, Any]:
        """Descrição de capacidades; nunca usada como prova de saúde."""
        return engine_module().storage_capabilities(selection)
