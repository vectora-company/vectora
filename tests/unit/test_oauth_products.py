"""Contratos entre o catálogo OAuth e o cliente Vectora."""

from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException, Request

from backend.auth.http.handlers import oauth
from backend.auth.oauth.oauth_credentials import integration_token
from backend.auth.oauth.oauth_products import oauth_products
from backend.tools.context import ToolContext


def test_catalogo_tem_ids_unicos_e_destinos_validos() -> None:
    products = oauth_products()
    assert len({product["id"] for product in products}) == len(products)
    for product in products:
        provider = product["id"]
        assert provider in oauth._BROKER_PROVIDERS
        assert oauth._REGISTRY_BY_ID[provider]["kind"] in {"oauth", "hybrid"}
        assert oauth._oauth_token_variable(provider)
        assert product["docs_url"].startswith("https://")
    assert oauth._oauth_token_variable("slack") == "SLACK_USER_TOKEN"
    assert oauth._oauth_token_variable("google") == "GOOGLE_ACCESS_TOKEN"


@pytest.mark.asyncio
async def test_desconectar_slack_preserva_token_do_bot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend.auth.rbac import auth

    delete = AsyncMock()
    monkeypatch.setattr(auth, "update_env_overrides", delete)
    request = cast(
        "Request",
        SimpleNamespace(state=SimpleNamespace(user=SimpleNamespace(id="user"))),
    )
    assert await oauth.disconnect_integration_oauth("slack", request) == {
        "status": "disconnected"
    }
    delete.assert_awaited_once_with(
        "user",
        {
            "SLACK_USER_TOKEN": None,
            "SLACK_USER_REFRESH_TOKEN": None,
            "SLACK_USER_EXPIRES_AT": None,
        },
    )
    with pytest.raises(HTTPException) as error:
        await oauth.disconnect_integration_oauth("unknown", request)
    assert error.value.status_code == 404


@pytest.mark.asyncio
async def test_token_oauth_isola_usuarios_e_preserva_chave_manual(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from backend.auth.rbac import auth

    async def values(user_id: str) -> dict[str, str]:
        return (
            {"LINEAR_OAUTH_TOKEN": "oauth"}
            if user_id == "alice"
            else {"LINEAR_API_KEY": "manual"}
        )

    monkeypatch.setattr(auth, "get_env_overrides", values)
    alice = cast("ToolContext", SimpleNamespace(user_id="alice", _extra={}))
    bob = cast("ToolContext", SimpleNamespace(user_id="bob", _extra={}))
    assert await integration_token(
        alice, "linear", "LINEAR_OAUTH_TOKEN", "LINEAR_API_KEY"
    ) == ("oauth", True)
    assert await integration_token(
        bob, "linear", "LINEAR_OAUTH_TOKEN", "LINEAR_API_KEY"
    ) == ("manual", False)


@pytest.mark.asyncio
async def test_renova_token_expirado_sem_expor_segredos(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import httpx

    from backend.auth.rbac import auth
    from backend.auth.oauth import oauth_credentials

    monkeypatch.setattr(oauth_credentials, "services_enabled", lambda: True)
    monkeypatch.setattr(
        auth,
        "get_env_overrides",
        AsyncMock(
            return_value={
                "LINEAR_OAUTH_TOKEN": "expired",
                "LINEAR_OAUTH_REFRESH_TOKEN": "refresh",
                "LINEAR_OAUTH_EXPIRES_AT": "1",
            }
        ),
    )
    save = AsyncMock()
    monkeypatch.setattr(auth, "update_env_overrides", save)
    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            json={"accessToken": "new", "refreshToken": "rotated", "expiresIn": 3600},
        )
    )
    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: client(transport=transport, **kw)
    )
    ctx = cast("ToolContext", SimpleNamespace(user_id="alice", _extra={}))
    assert await integration_token(
        ctx, "linear", "LINEAR_OAUTH_TOKEN", "LINEAR_API_KEY"
    ) == ("new", True)
    save.assert_awaited_once()
    assert save.await_args is not None
    assert save.await_args.args[0] == "alice"
    assert save.await_args.args[1]["LINEAR_OAUTH_REFRESH_TOKEN"] == "rotated"
