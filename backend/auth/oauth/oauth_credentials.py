"""Resolução e renovação de credenciais OAuth por usuário."""

from __future__ import annotations

import asyncio
import math
import os
import time
from typing import TYPE_CHECKING

from backend.host.availability import services_enabled

if TYPE_CHECKING:
    from backend.tools.context import ToolContext

_locks: dict[tuple[str, str], asyncio.Lock] = {}


def token_metadata_keys(token_variable: str) -> tuple[str, str]:
    """Retorna as chaves de renovação e expiração da credencial."""
    special_keys = {
        "GOOGLE_ACCESS_TOKEN": ("GOOGLE_REFRESH_TOKEN", "GOOGLE_TOKEN_EXPIRES_AT")
    }
    if token_variable in special_keys:
        return special_keys[token_variable]
    prefix = token_variable.removesuffix("_TOKEN")
    return prefix + "_REFRESH_TOKEN", prefix + "_EXPIRES_AT"


async def save_oauth_tokens(
    user_id: str,
    token_variable: str,
    access: str,
    refresh: str | None,
    expires_in: float | None,
) -> None:
    """Persiste a conexão completa de forma atômica."""
    from backend.auth.rbac import auth

    refresh_key, expiry_key = token_metadata_keys(token_variable)
    lifetime = (
        expires_in
        if expires_in and math.isfinite(expires_in) and expires_in > 0
        else None
    )
    await auth.update_env_overrides(
        user_id,
        {
            token_variable: access,
            refresh_key: refresh or None,
            expiry_key: str(time.time() + lifetime) if lifetime else None,
        },
        source="oauth",
    )


async def resolve_oauth_token(
    user_id: str, provider: str, token_variable: str
) -> tuple[str, bool]:
    """Resolve a conexão do usuário e renova tokens expirados."""
    from backend.auth.rbac import auth

    async with _locks.setdefault((user_id, provider), asyncio.Lock()):
        values = await auth.get_env_overrides(user_id)
        token = values.get(token_variable, "")
        refresh_key, expiry_key = token_metadata_keys(token_variable)
        refresh = values.get(refresh_key, "")
        try:
            expires = float(values.get(expiry_key, "0"))
        except ValueError:
            expires = 0
        if not token or not refresh or (expires and expires > time.time() + 60):
            return token, bool(token)
        if not services_enabled():
            raise RuntimeError("Serviços OAuth desabilitados.")
        import httpx

        broker = os.getenv(
            "VECTORA_OAUTH_BROKER_URL", "https://services.vectora.company"
        ).rstrip("/")
        async with httpx.AsyncClient(timeout=25) as client:
            response = await client.post(
                f"{broker}/oauth/integrations/{provider}/refresh",
                json={"refreshToken": refresh},
            )
        if response.status_code == 401:
            raise RuntimeError("Reconecte a integração OAuth.")
        response.raise_for_status()
        data = response.json()
        renewed = data.get("accessToken")
        if not isinstance(renewed, str) or not renewed:
            raise RuntimeError("Não foi possível renovar o token OAuth.")
        rotated = data.get("refreshToken")
        lifetime = data.get("expiresIn")
        await save_oauth_tokens(
            user_id,
            token_variable,
            renewed,
            rotated if isinstance(rotated, str) and rotated else refresh,
            lifetime if isinstance(lifetime, (int, float)) else None,
        )
        return renewed, True


async def integration_token(
    ctx: ToolContext | None,
    provider: str,
    token_variable: str,
    manual_variable: str,
) -> tuple[str, bool]:
    """Retorna o token e indica se ele veio de OAuth."""
    if ctx is None:
        return os.environ.get(manual_variable, ""), False
    token, oauth = await resolve_oauth_token(ctx.user_id, provider, token_variable)
    if token:
        return token, oauth
    from backend.auth.rbac import auth

    values = await auth.get_env_overrides(ctx.user_id)
    manual = values.get(manual_variable, "")
    if not manual and bool(ctx._extra.get("allow_global_credentials")):
        manual = os.environ.get(manual_variable, "")
    return manual, False
