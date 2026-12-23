"""Renovação OAuth e isolamento de credenciais Google."""

from __future__ import annotations

import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from backend.auth.oauth.google_oauth import google_access_token


@pytest.mark.asyncio
async def test_uses_only_current_users_token() -> None:
    with patch(
        "backend.auth.rbac.auth.get_env_overrides", new_callable=AsyncMock
    ) as read:
        read.return_value = {
            "GOOGLE_ACCESS_TOKEN": "alice",
            "GOOGLE_TOKEN_EXPIRES_AT": str(time.time() + 3600),
            "GOOGLE_REFRESH_TOKEN": "refresh",
        }
        assert await google_access_token("alice") == "alice"
        read.assert_awaited_once_with("alice")


@pytest.mark.asyncio
async def test_expired_token_is_renewed_for_same_user() -> None:
    response = MagicMock()
    response.status_code = 200
    response.json.return_value = {
        "accessToken": "new",
        "expiresIn": 3600,
        "refreshToken": "rotated",
    }
    client = AsyncMock()
    client.post.return_value = response
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=client)
    context.__aexit__ = AsyncMock(return_value=False)
    with (
        patch(
            "backend.auth.rbac.auth.get_env_overrides",
            new_callable=AsyncMock,
            return_value={
                "GOOGLE_ACCESS_TOKEN": "old",
                "GOOGLE_REFRESH_TOKEN": "refresh",
                "GOOGLE_TOKEN_EXPIRES_AT": "0",
            },
        ),
        patch(
            "backend.auth.rbac.auth.update_env_overrides",
            new_callable=AsyncMock,
        ) as write,
        patch(
            "backend.auth.oauth.oauth_credentials.services_enabled", return_value=True
        ),
        patch("httpx.AsyncClient", return_value=context),
    ):
        assert await google_access_token("alice") == "new"
    write.assert_awaited_once()
    assert write.await_args is not None
    assert write.await_args.args[0] == "alice"
    assert write.await_args.args[1]["GOOGLE_REFRESH_TOKEN"] == "rotated"
    client.post.assert_awaited_once()
    assert client.post.await_args is not None
    assert client.post.await_args.kwargs["json"] == {"refreshToken": "refresh"}


@pytest.mark.asyncio
async def test_authenticated_user_never_falls_back_to_global_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GOOGLE_ACCESS_TOKEN", "global")
    with patch(
        "backend.auth.rbac.auth.get_env_overrides",
        new_callable=AsyncMock,
        return_value={},
    ):
        with pytest.raises(RuntimeError, match="Conecte"):
            await google_access_token("other")
