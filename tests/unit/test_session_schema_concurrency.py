from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from backend.storage.persistence.native.schema import setup_sqlite_session_schema
from backend.storage.persistence.native.session_store import SessionStore
from backend.storage.sqlite.pool import AsyncConnectionPool


@pytest.mark.asyncio
async def test_concurrent_session_schema_setup_does_not_block_session_creation(
    tmp_path: Path,
) -> None:
    database = tmp_path / "sessions.db"
    pools = [AsyncConnectionPool(database) for _ in range(3)]
    for pool in pools:
        await pool.open()

    stores = [SessionStore(pool) for pool in pools]
    try:
        await asyncio.gather(
            *(setup_sqlite_session_schema(pool) for pool in pools),
            stores[0].create_session("concurrent-chat", user_id="local"),
        )
        assert await stores[0].get_session("concurrent-chat") is not None
    finally:
        await asyncio.gather(*(pool.close() for pool in pools))


@pytest.mark.asyncio
async def test_session_schema_setup_does_not_rebuild_current_indexes(
    tmp_path: Path,
) -> None:
    pool = AsyncConnectionPool(tmp_path / "sessions.db")
    await pool.open()
    try:
        await setup_sqlite_session_schema(pool)
        async with pool.acquire() as connection:
            before = await connection.execute_fetchall("PRAGMA schema_version")
        before_row = next(iter(before), None)
        assert before_row is not None

        await setup_sqlite_session_schema(pool)
        async with pool.acquire() as connection:
            after = await connection.execute_fetchall("PRAGMA schema_version")
        after_row = next(iter(after), None)
        assert after_row is not None

        assert before_row[0] == after_row[0]
    finally:
        await pool.close()
