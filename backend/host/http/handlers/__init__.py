"""Routers REST/SSE da API da Vectora — um módulo por domínio.

Cada submódulo expõe um `router: APIRouter` (e, em alguns casos, routers
auxiliares) montados em `src.api.server.create_app()`. Reexporta todos aqui
para que o factory importe direto de `src.api.handlers`.
"""

from __future__ import annotations

from backend.auth.http.handlers.auth import router as auth_router
from backend.auth.http.handlers.oauth import router as oauth_router
from backend.chat.http.handlers.chat import router as chat_router
from backend.conversations.http.handlers.share import router as share_router
from backend.conversations.http.handlers.threads import router as threads_router
from backend.files.http.handlers.artifacts import router as artifacts_router
from backend.files.http.handlers.url_preview import router as url_preview_router
from backend.files.http.handlers.workspaces import router as workspaces_router
from backend.files.http.handlers.workspaces import view_router as workspaces_view_router
from backend.files.http.handlers.workspaces import (
    workspace_scoped_router as workspaces_scoped_view_router,
)
from backend.host.http.handlers.admin import router as admin_router
from backend.mcp.http.handlers.plugins import router as plugins_router
from backend.mcp.http.handlers.skills import router as skills_router
from backend.memory.http.handlers.memory import router as memory_router
from backend.onboarding.http.handlers.license import router as license_router
from backend.tools.http.handlers.tools import router as tools_router
from backend.workbenches.terminal.http.handlers.terminal import (
    router as terminal_router,
)

__all__ = [
    "admin_router",
    "artifacts_router",
    "auth_router",
    "chat_router",
    "license_router",
    "memory_router",
    "oauth_router",
    "plugins_router",
    "share_router",
    "skills_router",
    "terminal_router",
    "threads_router",
    "tools_router",
    "url_preview_router",
    "workspaces_router",
    "workspaces_scoped_view_router",
    "workspaces_view_router",
]
