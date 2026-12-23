"""Consultas de contas HubSpot, Canva e Airtable."""

from backend.auth.oauth.oauth_http import oauth_json_get
from backend.tools.context import ToolContext
from backend.tools.registry import ToolExtras, vtool


@vtool(extras=ToolExtras(destructive=False, category="integrations", icon="users"))
async def hubspot_list_contacts(limit: int = 50, ctx: ToolContext | None = None) -> str:
    """Lista contatos do HubSpot.

    Args:
        limit: Número máximo de contatos, até 100.
    """
    return await oauth_json_get(
        "hubspot",
        "https://api.hubapi.com/crm/v3/objects/contacts",
        {
            "limit": str(max(1, min(limit, 100))),
            "properties": "firstname,lastname,email",
        },
        ctx,
    )


@vtool(extras=ToolExtras(destructive=False, category="integrations", icon="image"))
async def canva_list_designs(ctx: ToolContext | None = None) -> str:
    """Lista os designs disponíveis na conta Canva conectada."""
    return await oauth_json_get(
        "canva", "https://api.canva.com/rest/v1/designs", {}, ctx
    )


@vtool(extras=ToolExtras(destructive=False, category="integrations", icon="database"))
async def airtable_list_bases(ctx: ToolContext | None = None) -> str:
    """Lista as bases disponíveis na conta Airtable conectada."""
    return await oauth_json_get(
        "airtable", "https://api.airtable.com/v0/meta/bases", {}, ctx
    )
