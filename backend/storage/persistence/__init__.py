"""Persistência de estado: checkpoints de workspace, KV transiente e traces.

``checkpoint.py`` (revisões de workspace via git/snapshot — rewind),
``kv.py`` (KV genérico com fallback Redis/SQLite) e ``tracer.py`` (coleta
de traces de execução do grafo para diagnóstico).

Lazy imports (``__getattr__``) — mesmo padrão de ``backend.mcp`` — evitam
puxar aiosqlite/Redis no import do pacote quando só um submódulo
específico é necessário.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

__all__ = [
    "get_kv",
    "tracer",
]


if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from backend.core.observability.tracer import VectoraTracer
    from backend.storage.persistence.kv import KV


def __getattr__(name: str) -> Callable[[], Awaitable[KV]] | VectoraTracer:
    if name == "get_kv":
        from backend.storage.persistence.kv import get_kv

        return get_kv
    if name == "tracer":
        from backend.core.observability.tracer import tracer

        return tracer
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
