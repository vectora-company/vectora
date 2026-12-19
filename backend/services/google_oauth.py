"""Resolução de tokens Google por usuário para Gmail e Drive."""

from __future__ import annotations

import asyncio
import os
import time

from backend.rbac import auth
from backend.services.availability import services_enabled

_locks: dict[str, asyncio.Lock] = {}


async def google_access_token(user_id: str) -> str:
    """Renova o token quando necessário, mantendo as credenciais no usuário."""
    async with _locks.setdefault(user_id, asyncio.Lock()):
        values = await auth.get_env_overrides(user_id)
        token = values.get("GOOGLE_ACCESS_TOKEN", "")
        refresh = values.get("GOOGLE_REFRESH_TOKEN", "")
        try:
            expires = float(values.get("GOOGLE_TOKEN_EXPIRES_AT", "0"))
        except ValueError:
            expires = 0
        if token and (not refresh or expires > time.time() + 60):
            return token
        if refresh and services_enabled():
            import httpx

            broker = os.getenv(
                "VECTORA_OAUTH_BROKER_URL", "https://services.vectora.company"
            ).rstrip("/")
            async with httpx.AsyncClient(timeout=25) as client:
                response = await client.post(
                    f"{broker}/oauth/integrations/google/refresh",
                    json={"refreshToken": refresh},
                )
            if response.status_code == 401:
                raise RuntimeError("Conecte novamente sua conta Google em Integrações.")
            response.raise_for_status()
            data = response.json()
            renewed = data.get("accessToken")
            if not isinstance(renewed, str) or not renewed:
                raise RuntimeError("Não foi possível renovar a conexão Google.")
            lifetime = data.get("expiresIn")
            await auth.set_env_override(
                user_id, "GOOGLE_ACCESS_TOKEN", renewed, source="oauth"
            )
            await auth.set_env_override(
                user_id,
                "GOOGLE_TOKEN_EXPIRES_AT",
                str(
                    time.time()
                    + (
                        lifetime
                        if isinstance(lifetime, (int, float)) and lifetime > 0
                        else 300
                    )
                ),
                source="oauth",
            )
            rotated = data.get("refreshToken")
            if isinstance(rotated, str) and rotated:
                await auth.set_env_override(
                    user_id, "GOOGLE_REFRESH_TOKEN", rotated, source="oauth"
                )
            return renewed
        if token:
            return token
        if user_id == "local" and (manual := os.getenv("GOOGLE_ACCESS_TOKEN", "")):
            return manual
        raise RuntimeError("Conecte sua conta Google em Integrações.")
