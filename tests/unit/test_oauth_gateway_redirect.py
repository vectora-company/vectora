"""OAuth redirect_uri via gateway quando token disponível."""

from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest


@pytest.fixture
def gateway_token_file(tmp_path: Path) -> Path:
    return tmp_path / "gateway_token"


class TestGatewayRedirectUri:
    def test_usa_gateway_quando_token_existe(self, gateway_token_file: Path) -> None:
        gateway_token_file.write_text("abc123")
        from backend.auth.http.handlers.oauth import _gateway_callback_url

        url = _gateway_callback_url("github", token_path=gateway_token_file)
        assert url == "https://abc123.vectora.chat/auth/github/callback"

    def test_retorna_none_sem_token(self, gateway_token_file: Path) -> None:
        from backend.auth.http.handlers.oauth import _gateway_callback_url

        url = _gateway_callback_url("github", token_path=gateway_token_file)
        assert url is None

    def test_funciona_com_providers_oauth_centralizados(
        self, gateway_token_file: Path
    ) -> None:
        gateway_token_file.write_text("xyz789")
        from backend.auth.http.handlers.oauth import _gateway_callback_url

        assert _gateway_callback_url("google", token_path=gateway_token_file) == (
            "https://xyz789.vectora.chat/auth/google/callback"
        )


class TestGithubCfgRedirect:
    def test_env_var_tem_prioridade_sobre_gateway(
        self, gateway_token_file: Path
    ) -> None:
        gateway_token_file.write_text("abc123")
        env = {
            "GITHUB_OAUTH_CLIENT_ID": "cid",
            "GITHUB_OAUTH_CLIENT_SECRET": "csec",
            "GITHUB_OAUTH_REDIRECT_URI": "https://custom.example.com/auth/github/callback",
        }
        from backend.auth.http.handlers.oauth import _github_cfg

        with patch.dict(os.environ, env):
            with patch(
                "backend.auth.http.handlers.oauth._GATEWAY_TOKEN_PATH",
                gateway_token_file,
            ):
                _, _, redirect_uri = _github_cfg()
        assert redirect_uri == "https://custom.example.com/auth/github/callback"

    def test_usa_gateway_quando_nao_ha_env_var(self, gateway_token_file: Path) -> None:
        gateway_token_file.write_text("abc123")
        env = {
            "GITHUB_OAUTH_CLIENT_ID": "cid",
            "GITHUB_OAUTH_CLIENT_SECRET": "csec",
        }
        env.pop("GITHUB_OAUTH_REDIRECT_URI", None)
        from backend.auth.http.handlers.oauth import _github_cfg

        with patch.dict(os.environ, env, clear=False):
            os.environ.pop("GITHUB_OAUTH_REDIRECT_URI", None)
            with patch(
                "backend.auth.http.handlers.oauth._GATEWAY_TOKEN_PATH",
                gateway_token_file,
            ):
                _, _, redirect_uri = _github_cfg()
        assert redirect_uri == "https://abc123.vectora.chat/auth/github/callback"

    def test_usa_localhost_sem_gateway_sem_env_var(
        self, gateway_token_file: Path
    ) -> None:
        env = {
            "GITHUB_OAUTH_CLIENT_ID": "cid",
            "GITHUB_OAUTH_CLIENT_SECRET": "csec",
        }
        from backend.auth.http.handlers.oauth import _github_cfg

        with patch.dict(os.environ, env, clear=False):
            os.environ.pop("GITHUB_OAUTH_REDIRECT_URI", None)
            with patch(
                "backend.auth.http.handlers.oauth._GATEWAY_TOKEN_PATH",
                gateway_token_file,
            ):
                _, _, redirect_uri = _github_cfg()
        assert redirect_uri == "http://localhost:8080/auth/github/callback"


class TestIntegrationBroker:
    @pytest.mark.asyncio
    async def test_lista_provedores_sem_licenca(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import httpx

        from backend.auth.http.handlers import oauth

        monkeypatch.delenv("VECTORA_OAUTH_SECRET", raising=False)
        monkeypatch.delenv("VECTORA_NO_SERVICES", raising=False)
        monkeypatch.setenv("VECTORA_OAUTH_BROKER_URL", "https://services.example")
        monkeypatch.setattr(oauth, "_broker_provider_cache", None)
        transport = httpx.MockTransport(
            lambda request: httpx.Response(
                200, json={"providers": ["github", "google", "unknown"]}
            )
        )
        real_client = httpx.AsyncClient
        monkeypatch.setattr(
            httpx, "AsyncClient", lambda **kw: real_client(transport=transport, **kw)
        )
        assert await oauth._broker_providers() == {"github", "google"}

    @pytest.mark.asyncio
    async def test_inicia_sem_gateway_ou_conta_vectora(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import asyncio
        import hashlib
        import json

        import httpx

        from backend.auth.http.handlers import oauth

        monkeypatch.delenv("VECTORA_OAUTH_SECRET", raising=False)
        monkeypatch.delenv("VECTORA_NO_SERVICES", raising=False)
        monkeypatch.setenv("VECTORA_OAUTH_BROKER_URL", "https://services.example")
        oauth._integration_jobs.clear()
        seen: list[dict[str, str]] = []

        def respond(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/start"):
                seen.append(json.loads(request.content))
                assert "X-Vectora-Token" not in request.headers
                return httpx.Response(
                    200,
                    json={
                        "state": "a" * 64,
                        "authorizationUrl": "https://github.com/login/oauth/authorize",
                    },
                )
            return httpx.Response(403)

        transport = httpx.MockTransport(respond)
        real_client = httpx.AsyncClient
        monkeypatch.setattr(
            httpx, "AsyncClient", lambda **kw: real_client(transport=transport, **kw)
        )
        state, url = await oauth._begin_integration("local", "github")
        assert url.startswith("https://github.com/")
        job = oauth._integration_jobs[state]
        assert job.user_id == "local"
        assert job.task is not None
        await asyncio.wait_for(job.task, 2)
        assert job.status == "error"
        assert len(seen[0]["claimHash"]) == hashlib.sha256().digest_size * 2
        oauth._integration_jobs.clear()

    @pytest.mark.asyncio
    async def test_provedor_desconhecido_e_services_desligado(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from fastapi import HTTPException

        from backend.auth.http.handlers import oauth

        monkeypatch.setenv("VECTORA_NO_SERVICES", "1")
        assert await oauth._broker_providers() == set()
        with pytest.raises(HTTPException) as error:
            await oauth._begin_integration("local", "github")
        assert error.value.status_code == 503


@pytest.mark.asyncio
async def test_resultado_salva_apenas_no_usuario_que_iniciou(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import time
    from unittest.mock import AsyncMock

    import httpx

    from backend.auth.http.handlers import oauth
    from backend.auth.rbac import auth

    monkeypatch.delenv("VECTORA_NO_SERVICES", raising=False)
    monkeypatch.setenv("VECTORA_OAUTH_BROKER_URL", "https://services.example")
    save = AsyncMock()
    monkeypatch.setattr(auth, "update_env_overrides", save)
    transport = httpx.MockTransport(
        lambda _request: httpx.Response(
            200,
            json={
                "provider": "google",
                "accessToken": "access",
                "refreshToken": "refresh",
            },
        )
    )
    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: real_client(transport=transport, **kw)
    )
    job = oauth.IntegrationJob("local", "google", time.monotonic() + 10)
    await oauth._poll_integration("a" * 64, "v" * 43, job)
    assert job.status == "connected"
    save.assert_awaited_once_with(
        "local",
        {
            "GOOGLE_ACCESS_TOKEN": "access",
            "GOOGLE_REFRESH_TOKEN": "refresh",
            "GOOGLE_TOKEN_EXPIRES_AT": None,
        },
        source="oauth",
    )
