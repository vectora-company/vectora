"""Testes do login smart com GitHub/Google (`/auth/oauth/*`).

O Services é simulado na fronteira HTTP (``httpx.AsyncClient`` do
handler); banco SQLite temporário e app reais, mesmo padrão de
``test_api_oidc.py``. Nenhuma credencial real é usada.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
from collections.abc import Iterator
from pathlib import Path
from types import TracebackType
from unittest.mock import AsyncMock

import pytest
from aiosqlite import Connection
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.core.types.contracts import JsonObject, JsonValue


class _FakeResponse:
    def __init__(self, payload: JsonObject, status_code: int) -> None:
        self._payload = payload
        self.status_code = status_code

    def json(self) -> JsonObject:
        return self._payload


def _patch_services(
    monkeypatch: pytest.MonkeyPatch,
    routes: dict[str, list[tuple[JsonObject, int]]],
) -> list[tuple[str, str, JsonObject]]:
    """Simula o Services: fila de respostas por fragmento de URL."""
    from backend.auth.http.handlers import account_oauth as handler

    calls: list[tuple[str, str, JsonObject]] = []
    queues = {fragment: list(items) for fragment, items in routes.items()}

    class _FakeClient:
        def __init__(self, *args: JsonValue, **kwargs: JsonValue) -> None: ...

        async def __aenter__(self) -> _FakeClient:
            return self

        async def __aexit__(
            self,
            _exc_type: type[BaseException] | None,
            _exc: BaseException | None,
            _traceback: TracebackType | None,
        ) -> None: ...

        async def _next(self, method: str, url: str, body: JsonObject) -> _FakeResponse:
            calls.append((method, url, body))
            for fragment, queue in queues.items():
                if fragment in url and queue:
                    payload, status = queue.pop(0)
                    return _FakeResponse(payload, status)
            return _FakeResponse({}, 500)

        async def get(self, url: str, **kwargs: JsonValue) -> _FakeResponse:
            return await self._next("GET", url, {})

        async def post(
            self, url: str, json: JsonObject | None = None, **kwargs: JsonValue
        ) -> _FakeResponse:
            return await self._next("POST", url, json or {})

    monkeypatch.setattr(handler.httpx, "AsyncClient", _FakeClient)
    return calls


@pytest.fixture
def app_and_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[FastAPI]:
    db_file = str(tmp_path / "test_api_account_oauth.db")
    os.environ["VECTORA_AUTH_REQUIRED"] = "true"
    monkeypatch.delenv("VECTORA_NO_SERVICES", raising=False)

    import aiosqlite

    import backend.auth.rbac.auth as auth_mod
    from backend.auth.http.handlers import account_oauth as handler

    auth_mod._db_conn = None
    handler._pending.clear()
    monkeypatch.setattr(auth_mod, "_get_secret", lambda: "account-oauth-test-secret")

    async def _patched_get_db() -> Connection:
        if auth_mod._db_conn is not None:
            return auth_mod._db_conn
        conn = await aiosqlite.connect(db_file)
        conn.row_factory = aiosqlite.Row
        await conn.execute("PRAGMA journal_mode=WAL")
        await auth_mod._ensure_schema(conn)
        auth_mod._db_conn = conn
        return conn

    monkeypatch.setattr(auth_mod, "_get_db", _patched_get_db)

    # Persistência de tokens capturada, sem tocar no config.toml real.
    persisted: JsonObject = {}
    import backend.onboarding.license as license_mod

    def _write_token(token: str) -> None:
        persisted["vectora_token"] = token

    def _write_section(section: str, values: JsonObject) -> None:
        persisted[section] = dict(values)

    monkeypatch.setattr(license_mod, "write_token_to_config", _write_token)
    monkeypatch.setattr(license_mod, "write_config_section", _write_section)
    monkeypatch.setattr(license_mod, "clear_license_cache", lambda: None)
    monkeypatch.setattr(
        license_mod, "validate_license_async", AsyncMock(return_value=None)
    )

    from backend.host.http.server import create_app

    app = create_app(serve_static=False)
    app.state.persisted = persisted
    yield app

    async def _close() -> None:
        if auth_mod._db_conn is not None:
            await auth_mod._db_conn.close()
            auth_mod._db_conn = None

    asyncio.run(_close())
    os.environ["VECTORA_AUTH_REQUIRED"] = "false"


@pytest.fixture
def client(app_and_db: FastAPI) -> TestClient:
    return TestClient(app_and_db, raise_server_exceptions=False)


def _success_payload(email: str = "bruno@example.com") -> JsonObject:
    return {
        "provider": "github",
        "session_token": "session-abc",
        "expires_at": "2027-01-01T00:00:00Z",
        "vectora_token": "vectora-xyz",
        "created": True,
        "linked": False,
        "user": {
            "id": "svc-1",
            "email": email,
            "full_name": "Bruno Exemplo",
            "avatar_url": "https://example.com/avatar.png",
            "country": "BR",
            "language": "pt",
            "email_verified": True,
            "role": "member",
        },
    }


def _start_ok() -> tuple[JsonObject, int]:
    return (
        {
            "state": "state-1",
            "authorizationUrl": "https://github.com/login/oauth/authorize?x=1",
            "expiresIn": 300,
        },
        200,
    )


class TestProviders:
    def test_lista_provedores_configurados(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_services(
            monkeypatch,
            {"/auth/oauth/providers": [({"providers": ["github", "google"]}, 200)]},
        )
        r = client.get("/auth/oauth/providers")
        assert r.status_code == 200
        assert r.json() == {"providers": ["github", "google"]}

    def test_services_indisponivel_esconde_sem_quebrar(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_services(monkeypatch, {"/auth/oauth/providers": [({}, 503)]})
        r = client.get("/auth/oauth/providers")
        assert r.status_code == 200
        assert r.json() == {"providers": []}


class TestStart:
    def test_start_manda_so_hash_e_devolve_url(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls = _patch_services(monkeypatch, {"/start": [_start_ok()]})
        r = client.post("/auth/oauth/github/start", json={})
        assert r.status_code == 200
        assert r.json()["authorizationUrl"].startswith("https://github.com/")
        body = calls[0][2]
        assert set(body) == {"claimHash"}
        claim_hash = body["claimHash"]
        assert isinstance(claim_hash, str)
        assert len(claim_hash) == 64
        int(claim_hash, 16)  # hex

    def test_provedor_desconhecido_e_404(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_services(monkeypatch, {})
        r = client.post("/auth/oauth/gitlab/start", json={})
        assert r.status_code == 404
        assert r.json() == {"error": "provider_not_supported"}

    def test_erro_do_services_e_repassado(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_services(
            monkeypatch,
            {"/start": [({"error": "provider_not_configured"}, 503)]},
        )
        r = client.post("/auth/oauth/google/start", json={})
        assert r.status_code == 503
        assert r.json() == {"error": "provider_not_configured"}


class TestResult:
    def test_polling_pendente_depois_entra_e_persiste(
        self,
        client: TestClient,
        app_and_db: FastAPI,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        calls = _patch_services(
            monkeypatch,
            {
                "/start": [_start_ok()],
                "/result/": [({}, 202), (_success_payload(), 200)],
            },
        )
        assert client.post("/auth/oauth/github/start", json={}).status_code == 200

        pending = client.post("/auth/oauth/github/result/state-1", json={})
        assert pending.status_code == 202

        done = client.post("/auth/oauth/github/result/state-1", json={})
        assert done.status_code == 200
        user = done.json()["user"]
        assert user["email"] == "bruno@example.com"
        assert user["name"] == "Bruno Exemplo"
        assert user["avatar_url"] == "https://example.com/avatar.png"
        assert user["role"] == "root"  # primeiro usuário da instância
        # Sessão local nos cookies httpOnly, a mesma do e-mail/senha.
        cookies = done.headers.get_list("set-cookie")
        assert any(c.startswith("vectora_access=") for c in cookies)
        assert any(c.startswith("vectora_refresh=") for c in cookies)
        # Tokens da conta persistidos, sem vazar na resposta.
        assert app_and_db.state.persisted["vectora_token"] == "vectora-xyz"
        assert app_and_db.state.persisted["account"]["session_token"] == "session-abc"
        assert "session-abc" not in done.text
        assert "vectora-xyz" not in done.text
        # O resgate usa o verificador cujo hash foi mandado no start.
        claim_hash = calls[0][2]["claimHash"]
        verifier = calls[-1][2]["verifier"]
        assert isinstance(verifier, str)
        assert 43 <= len(verifier) <= 128
        assert hashlib.sha256(verifier.encode()).hexdigest() == claim_hash
        # /auth/me enxerga nome, e-mail e avatar.
        me = client.get("/auth/me")
        assert me.status_code == 200
        assert me.json()["avatar_url"] == "https://example.com/avatar.png"

    def test_conta_existente_entra_sem_duplicar(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import backend.auth.rbac.auth as auth_mod

        asyncio.run(
            auth_mod.signup("bruno@example.com", "senha-forte-123", name="Bruno Local")
        )
        _patch_services(
            monkeypatch,
            {"/start": [_start_ok()], "/result/": [(_success_payload(), 200)]},
        )
        client.post("/auth/oauth/github/start", json={})
        done = client.post("/auth/oauth/github/result/state-1", json={})
        assert done.status_code == 200
        # Nome editado localmente não é sobrescrito pelo provedor.
        assert done.json()["user"]["name"] == "Bruno Local"
        assert done.json()["user"]["avatar_url"] == "https://example.com/avatar.png"

    def test_conta_sem_acesso_nao_fura_cadastro_fechado(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import backend.auth.rbac.auth as auth_mod

        asyncio.run(auth_mod.signup("root@example.com", "senha-forte-123"))
        _patch_services(
            monkeypatch,
            {"/start": [_start_ok()], "/result/": [(_success_payload(), 200)]},
        )
        client.post("/auth/oauth/github/start", json={})
        done = client.post("/auth/oauth/github/result/state-1", json={})
        assert done.status_code == 403
        assert done.json() == {"error": "account_not_invited"}

    def test_convite_valido_cadastra_com_role_do_convite(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        import backend.auth.rbac.auth as auth_mod

        root, _, _ = asyncio.run(auth_mod.signup("root@example.com", "senha-forte-123"))
        invite_token, _ = asyncio.run(
            auth_mod.create_invite(root.id, role="admin", email="bruno@example.com")
        )
        _patch_services(
            monkeypatch,
            {"/start": [_start_ok()], "/result/": [(_success_payload(), 200)]},
        )
        client.post("/auth/oauth/github/start", json={"invite_token": invite_token})
        done = client.post("/auth/oauth/github/result/state-1", json={})
        assert done.status_code == 200
        assert done.json()["user"]["role"] == "admin"

    def test_erro_terminal_do_services_e_repassado_e_encerra(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_services(
            monkeypatch,
            {
                "/start": [_start_ok()],
                "/result/": [({"error": "email_not_verified"}, 400)],
            },
        )
        client.post("/auth/oauth/github/start", json={})
        r = client.post("/auth/oauth/github/result/state-1", json={})
        assert r.status_code == 400
        assert r.json() == {"error": "email_not_verified"}
        again = client.post("/auth/oauth/github/result/state-1", json={})
        assert again.status_code == 404
        assert again.json() == {"error": "invalid_transaction"}

    def test_state_desconhecido_e_404(
        self, client: TestClient, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _patch_services(monkeypatch, {})
        r = client.post("/auth/oauth/github/result/inexistente", json={})
        assert r.status_code == 404
        assert r.json() == {"error": "invalid_transaction"}
