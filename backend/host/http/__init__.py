"""Vectora API — FastAPI + SSE streaming.

Reexporta `create_app()` de forma preguiçosa: importar submódulos como
`backend.host.http.schemas` não pode montar a app nem fechar ciclo com
os handlers dos módulos que consomem esses schemas.
"""

from __future__ import annotations

from types import FunctionType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from backend.host.http.server import create_app

__all__ = ["create_app"]


def __getattr__(name: str) -> FunctionType:
    if name == "create_app":
        from backend.host.http.server import create_app

        return create_app
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
