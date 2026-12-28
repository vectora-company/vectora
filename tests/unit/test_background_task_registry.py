"""Testes de ownership e shutdown para tarefas curtas em background."""

from __future__ import annotations

import asyncio

import pytest

from backend.scheduling import background_task_registry
from backend.scheduling.background_task_registry import (
    close_background_tasks,
    spawn_background,
)


@pytest.mark.asyncio
async def test_tarefa_concluida_sai_do_registry() -> None:
    completed = asyncio.Event()

    async def work() -> None:
        completed.set()

    task = spawn_background(work(), name="test-completed")
    await task
    await asyncio.sleep(0)

    assert completed.is_set()
    assert task not in background_task_registry._tasks


@pytest.mark.asyncio
async def test_shutdown_cancela_e_aguarda_tarefa_que_excede_timeout() -> None:
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def work() -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.set()

    task = spawn_background(work(), name="test-blocked")
    await started.wait()

    await close_background_tasks(timeout_seconds=0.01)

    assert task.cancelled()
    assert cancelled.is_set()
    assert not background_task_registry._tasks
