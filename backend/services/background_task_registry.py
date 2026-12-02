"""Supervisão de tarefas curtas disparadas sem bloquear handlers.

Use para trabalho best-effort que precisa responder antes de a operação
terminar, mas ainda deve permanecer referenciado e ser recolhido no shutdown.
Jobs longos e duráveis pertencem a `backend.scheduling.background_tasks`.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Coroutine

logger = logging.getLogger(__name__)
_tasks: set[asyncio.Task[None]] = set()


def spawn_background(
    coroutine: Coroutine[None, None, None], *, name: str
) -> asyncio.Task[None]:
    """Cria e mantém uma referência forte à tarefa até ela terminar."""
    task = asyncio.create_task(coroutine, name=name)
    _tasks.add(task)
    task.add_done_callback(_on_done)
    return task


def _on_done(task: asyncio.Task[None]) -> None:
    _tasks.discard(task)
    if task.cancelled():
        return
    error = task.exception()
    if error is not None:
        logger.error(
            "background_task.failed name=%s",
            task.get_name(),
            exc_info=(type(error), error, error.__traceback__),
        )


async def close_background_tasks(*, timeout_seconds: float = 5.0) -> None:
    """Drena tarefas curtas e cancela as restantes após timeout limitado."""
    deadline = asyncio.get_running_loop().time() + timeout_seconds
    while _tasks:
        pending = set(_tasks)
        remaining = deadline - asyncio.get_running_loop().time()
        if remaining <= 0:
            break
        done, still_pending = await asyncio.wait(pending, timeout=remaining)
        _tasks.difference_update(done)
        if still_pending:
            break

    pending = tuple(_tasks)
    for task in pending:
        task.cancel()
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)
