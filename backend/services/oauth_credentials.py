"""Resolução e renovação de credenciais OAuth por usuário."""

from __future__ import annotations

import asyncio
import os
import time
from typing import TYPE_CHECKING

from backend.services.availability import services_enabled

if TYPE_CHECKING:
    from backend.tools.context import ToolContext

_locks: dict[tuple[str, str], asyncio.Lock] = {}


async def integration_token(
    ctx: ToolContext | None,
    provider: str,
    token_variable: str,
    manual_variable: str,
) -> tuple[str, bool]:
    """Retorna o token e indica se ele veio de OAuth."""
    if ctx is None:
        return os.environ.get(manual_variable, ""), False
    from backend.rbac import auth

    async with _locks.setdefault((ctx.user_id, provider), asyncio.Lock()):
        values = await auth.get_env_overrides(ctx.user_id)
        token = values.get(token_variable, "")
        prefix = token_variable.removesuffix("_TOKEN")
        refresh = values.get(prefix + "_REFRESH_TOKEN", "")
        try:
            expires = float(values.get(prefix + "_EXPIRES_AT", "0"))
        except ValueError:
            expires = 0
        if token and refresh and expires and expires <= time.time() + 60:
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
            await auth.set_env_override(
                ctx.user_id, token_variable, renewed, source="oauth"
            )
            lifetime = data.get("expiresIn")
            if isinstance(lifetime, (int, float)) and lifetime > 0:
                await auth.set_env_override(
                    ctx.user_id,
                    prefix + "_EXPIRES_AT",
                    str(time.time() + lifetime),
                    source="oauth",
                )
            rotated = data.get("refreshToken")
            if isinstance(rotated, str) and rotated:
                await auth.set_env_override(
                    ctx.user_id, prefix + "_REFRESH_TOKEN", rotated, source="oauth"
                )
            return renewed, True
        if token:
            return token, True
        manual = values.get(manual_variable, "")
        if not manual and bool(ctx._extra.get("allow_global_credentials")):
            manual = os.environ.get(manual_variable, "")
        return manual, False
