"""Consulta playlists da conta Spotify conectada."""

from backend.auth.oauth.oauth_http import oauth_json_get
from backend.tools.context import ToolContext
from backend.tools.registry import ToolExtras, vtool


@vtool(extras=ToolExtras(destructive=False, category="integrations", icon="music"))
async def spotify_list_playlists(
    limit: int = 20, ctx: ToolContext | None = None
) -> str:
    """Lista playlists do usuário Spotify.

    Args:
        limit: Número máximo de playlists, entre 1 e 50.
    """
    return await oauth_json_get(
        "spotify",
        "https://api.spotify.com/v1/me/playlists",
        {"limit": str(max(1, min(limit, 50)))},
        ctx,
    )
