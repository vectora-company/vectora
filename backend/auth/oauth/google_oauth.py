"""Credenciais Google usadas pelas ferramentas Gmail e Drive."""

from __future__ import annotations

import os

from backend.auth.oauth.oauth_credentials import resolve_oauth_token


async def google_access_token(user_id: str) -> str:
    """Resolve a conexão Google do usuário pelo fluxo OAuth comum."""
    token, _ = await resolve_oauth_token(user_id, "google", "GOOGLE_ACCESS_TOKEN")
    if not token and user_id == "local":
        token = os.getenv("GOOGLE_ACCESS_TOKEN", "")
    if not token:
        raise RuntimeError("Conecte sua conta Google em Integrações.")
    return token
