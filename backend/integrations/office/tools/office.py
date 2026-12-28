"""Consultas somente leitura aos produtos Google Workspace e Microsoft Graph."""

from __future__ import annotations

import re
from typing import Literal

from backend.auth.oauth.oauth_http import oauth_json_get
from backend.tools.context import ToolContext
from backend.tools.registry import ToolExtras, vtool

GoogleResource = Literal[
    "calendar",
    "document",
    "spreadsheet",
    "presentation",
    "form",
    "tasklists",
    "contacts",
    "courses",
    "search_sites",
    "youtube_channels",
]
MicrosoftResource = Literal[
    "mail",
    "calendar",
    "files",
    "sites",
    "tasklists",
    "teams",
]

# Cada operação usa o token do produto cujo consentimento cobre a API.
_GOOGLE = {
    "calendar": (
        "google-calendar",
        "https://www.googleapis.com/calendar/v3/calendars/primary/events",
    ),
    "document": ("google-docs", "https://docs.googleapis.com/v1/documents/{id}"),
    "spreadsheet": (
        "google-sheets",
        "https://sheets.googleapis.com/v4/spreadsheets/{id}",
    ),
    "presentation": (
        "google-slides",
        "https://slides.googleapis.com/v1/presentations/{id}",
    ),
    "form": ("google-forms", "https://forms.googleapis.com/v1/forms/{id}"),
    "tasklists": (
        "google-tasks",
        "https://tasks.googleapis.com/tasks/v1/users/@me/lists",
    ),
    "contacts": (
        "google-contacts",
        "https://people.googleapis.com/v1/people/me/connections",
    ),
    "courses": ("google-classroom", "https://classroom.googleapis.com/v1/courses"),
    "search_sites": (
        "google-search-console",
        "https://www.googleapis.com/webmasters/v3/sites",
    ),
    "youtube_channels": ("youtube", "https://www.googleapis.com/youtube/v3/channels"),
}
_MICROSOFT = {
    "mail": ("outlook-mail", "/me/messages"),
    "calendar": ("outlook-calendar", "/me/events"),
    "files": ("onedrive", "/me/drive/root/children"),
    "sites": ("sharepoint", "/sites?search=*"),
    "tasklists": ("microsoft-todo", "/me/todo/lists"),
    "teams": ("microsoft-teams", "/me/joinedTeams"),
}


@vtool(extras=ToolExtras(destructive=False, category="integrations", icon="file-text"))
async def google_workspace_read(
    resource: GoogleResource, resource_id: str = "", ctx: ToolContext | None = None
) -> str:
    """Consulta dados do Google Workspace e canais do YouTube.

    Args:
        resource: Tipo de recurso a consultar.
        resource_id: ID do documento, planilha, apresentação ou formulário.
    """
    provider, url = _GOOGLE[resource]
    if "{id}" in url:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,256}", resource_id):
            return "Informe um ID válido do recurso."
        url = url.format(id=resource_id)
    params = {
        "calendar": {"maxResults": "50", "singleEvents": "true"},
        "tasklists": {"maxResults": "100"},
        "contacts": {
            "personFields": "names,emailAddresses,phoneNumbers",
            "pageSize": "100",
        },
        "courses": {"pageSize": "100"},
        "youtube_channels": {"part": "snippet,contentDetails", "mine": "true"},
    }.get(resource, {})
    return await oauth_json_get(provider, url, params, ctx)


@vtool(extras=ToolExtras(destructive=False, category="integrations", icon="file-text"))
async def microsoft_graph_read(
    resource: MicrosoftResource, ctx: ToolContext | None = None
) -> str:
    """Lista dados autorizados no Microsoft Graph.

    Args:
        resource: Tipo de recurso a consultar.
    """
    provider, path = _MICROSOFT[resource]
    return await oauth_json_get(
        provider, "https://graph.microsoft.com/v1.0" + path, {}, ctx
    )


@vtool(extras=ToolExtras(destructive=False, category="integrations", icon="file-text"))
async def microsoft_excel_read(item_id: str, ctx: ToolContext | None = None) -> str:
    """Lista as planilhas de uma pasta de trabalho Excel no OneDrive.

    Args:
        item_id: ID do arquivo no OneDrive.
    """
    if not re.fullmatch(r"[A-Za-z0-9!_.,=-]{1,256}", item_id):
        return "Informe um ID válido do arquivo."
    return await oauth_json_get(
        "excel",
        f"https://graph.microsoft.com/v1.0/me/drive/items/{item_id}/workbook/worksheets",
        {},
        ctx,
    )
