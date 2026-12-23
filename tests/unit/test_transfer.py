"""Contratos portáteis e fronteiras de segurança."""

import base64
import hashlib
import json
import sqlite3
from pathlib import Path

import pytest
from pydantic import BaseModel
from starlette.middleware.base import RequestResponseEndpoint

from backend.memory.memory_store import MemoryStore
from backend.onboarding.transfer.contracts import (
    ArtifactRecord,
    ConversationRecord,
    DataPayload,
    Kind,
    MemoryRecord,
    PortableConfig,
    PortableMessage,
    PortableUser,
    UsersPayload,
)
from backend.onboarding.transfer.data import apply_data
from backend.onboarding.transfer.envelope import export_file, inspect_file
from backend.onboarding.transfer.service import apply_users
from backend.settings import settings
from backend.storage.persistence.native.schema import SQLITE_SESSIONS_SCHEMA

FIXTURES = Path(__file__).parents[1] / "fixtures" / "transfer"


@pytest.mark.parametrize("origin", ["python", "rust"])
@pytest.mark.parametrize(
    ("kind", "model"),
    [("config", PortableConfig), ("users", UsersPayload), ("data", DataPayload)],
)
def test_shared_fixtures(origin: str, kind: Kind, model: type[BaseModel]) -> None:
    password = None if kind == "config" else "fixture-password-123"
    payload = inspect_file(
        (FIXTURES / f"{origin}-{kind}.vectora-{kind}").read_bytes(),
        kind,
        password=password,
    )
    assert isinstance(payload, model)


def test_config_rejects_identity_and_secrets() -> None:
    for key in (
        "user",
        "vectora_token",
        "auth_required",
        "password",
        "oauth",
        "api_key",
        "command",
        "path",
    ):
        with pytest.raises(ValueError):
            PortableConfig.model_validate({key: "SECRET-SENTINEL"})
    for value in ("/etc/passwd", "../secret", "https://example.test", "C:\\secret"):
        with pytest.raises(ValueError):
            PortableConfig.model_validate({"selectedModel": value})
    content = export_file("config", PortableConfig(theme="dark"))
    assert b"SECRET-SENTINEL" not in content
    assert b"SECRET-SENTINEL" not in base64.b64decode(json.loads(content)["payload"])


def test_tampering_and_unknown_versions_rejected() -> None:
    original = json.loads(export_file("config", PortableConfig(theme="dark")))
    for key, value in (
        ("format_version", 2),
        ("schema_version", 2),
        ("sha256", "0" * 64),
        ("kind", "users"),
    ):
        with pytest.raises(ValueError):
            inspect_file(json.dumps(original | {key: value}).encode(), "config")
    body = json.loads(base64.b64decode(original["payload"]))
    body["entries"][0]["data"] = base64.b64encode(b'{"theme":"light"}').decode()
    raw = json.dumps(body).encode()
    original["payload"] = base64.b64encode(raw).decode()
    original["sha256"] = hashlib.sha256(raw).hexdigest()
    with pytest.raises(ValueError):
        inspect_file(json.dumps(original).encode(), "config")
    with pytest.raises(ValueError):
        inspect_file(b'{"kind":"config","kind":"config"}', "config")


def test_users_require_encryption_and_do_not_include_credentials() -> None:
    users = UsersPayload(
        users=[
            PortableUser(
                source_id="u1",
                name="Pessoa",
                username="pessoa",
                email="pessoa@example.test",
                proposed_role="admin",
            )
        ]
    )
    with pytest.raises(ValueError):
        export_file("users", users)
    data = export_file("users", users, password="long-password-123")
    assert b"pessoa@example.test" not in data
    assert b"pessoa@example.test" not in base64.b64decode(json.loads(data)["payload"])
    with pytest.raises(ValueError):
        inspect_file(data, "users", password="incorrect-password")


def test_user_invites_do_not_replace_accounts_and_roll_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "vectora_home", tmp_path)
    with sqlite3.connect(tmp_path / "checkpoints.db") as db:
        db.executescript("""
        CREATE TABLE users (id TEXT, username TEXT, email TEXT);
        CREATE TABLE invites (token_hash TEXT, email TEXT, role TEXT, created_by TEXT, expires_at TEXT, created_at TEXT, used_at TEXT, portable_name TEXT, portable_username TEXT);
        INSERT INTO users VALUES ('existing','taken','taken@example.test');
        """)
    users = UsersPayload(
        users=[
            PortableUser(
                source_id="u1",
                name="One",
                username="one",
                email="one@example.test",
                proposed_role="root",
            ),
            PortableUser(
                source_id="u2",
                name="Two",
                username="taken",
                email="two@example.test",
                proposed_role="member",
            ),
        ]
    )
    with pytest.raises(ValueError):
        apply_users(
            users,
            {"u1": "member", "u2": "member"},
            allow_privileged=False,
            actor_id="admin",
        )
    with sqlite3.connect(tmp_path / "checkpoints.db") as db:
        assert db.execute("SELECT count(*) FROM invites").fetchone()[0] == 0
        assert db.execute("SELECT id FROM users").fetchone()[0] == "existing"
    with pytest.raises(ValueError):
        apply_users(users, {"u1": "root"}, allow_privileged=False, actor_id="admin")


def test_data_rolls_back_on_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "vectora_home", tmp_path)
    with sqlite3.connect(tmp_path / "sessions.db") as db:
        db.executescript(SQLITE_SESSIONS_SCHEMA)
    memory = MemoryStore(tmp_path / "context-memory.db")
    monkeypatch.setattr(
        "backend.onboarding.transfer.data.get_memory_store", lambda: memory
    )
    payload = DataPayload(
        records=[
            ConversationRecord(
                kind="conversation",
                source_id="t1",
                owner="u1",
                workspace=None,
                messages=[PortableMessage(role="user", text="Olá")],
            ),
            ArtifactRecord(
                kind="artifact",
                source_id="a1",
                owner="u1",
                workspace=None,
                media_type="image/png",
                content_base64="!!!!",
            ),
        ]
    )
    with pytest.raises(ValueError):
        apply_data(payload, {"u1": "target"}, {}, {"target"})
    with sqlite3.connect(tmp_path / "sessions.db") as db:
        assert db.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM messages").fetchone()[0] == 0


def test_conversation_import_is_additive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "vectora_home", tmp_path)
    with sqlite3.connect(tmp_path / "sessions.db") as db:
        db.executescript(SQLITE_SESSIONS_SCHEMA)
        db.execute(
            "INSERT INTO sessions VALUES ('existing','target',NULL,NULL,'chat','ask','now','now')"
        )
    memory = MemoryStore(tmp_path / "context-memory.db")
    monkeypatch.setattr(
        "backend.onboarding.transfer.data.get_memory_store", lambda: memory
    )
    payload = DataPayload(
        records=[
            ConversationRecord(
                kind="conversation",
                source_id="t1",
                owner="u1",
                workspace=None,
                messages=[PortableMessage(role="assistant", text="Olá")],
            )
        ]
    )
    mapping = apply_data(payload, {"u1": "target"}, {}, {"target"})
    assert mapping["t1"] != "existing"
    with sqlite3.connect(tmp_path / "sessions.db") as db:
        assert db.execute("SELECT count(*) FROM sessions").fetchone()[0] == 2
        assert (
            db.execute(
                "SELECT user_id FROM sessions WHERE thread_id='existing'"
            ).fetchone()[0]
            == "target"
        )


def test_config_export_and_apply_preserve_identity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend.onboarding.transfer.service import apply_config, config_for
    from backend.settings.workspace.runtime_settings import RuntimeSettings

    runtime = RuntimeSettings(tmp_path / "checkpoints.db")
    monkeypatch.setattr("backend.onboarding.transfer.service.runtime_settings", runtime)
    original = {
        "local": {
            "theme": "light",
            "language": "pt",
            "api_key": "SECRET-SENTINEL",
            "auth_required": True,
        },
        "other": {"theme": "dark"},
    }
    with sqlite3.connect(tmp_path / "checkpoints.db") as db:
        db.execute(
            "INSERT INTO app_settings VALUES (?,?,?)",
            ("frontend_prefs", json.dumps(original), "now"),
        )
        db.execute(
            "INSERT INTO app_settings VALUES (?,?,?)",
            ("local_user_name", "Bruno", "now"),
        )
    config = config_for("local")
    encoded = export_file("config", config)
    assert b"SECRET-SENTINEL" not in encoded
    assert b"SECRET-SENTINEL" not in base64.b64decode(json.loads(encoded)["payload"])
    with pytest.raises(ValueError):
        apply_config("local", PortableConfig(theme="dark"), ["auth_required"])
    apply_config("local", PortableConfig(theme="dark"), ["theme"])
    with sqlite3.connect(tmp_path / "checkpoints.db") as db:
        prefs = json.loads(
            db.execute(
                "SELECT value FROM app_settings WHERE key='frontend_prefs'"
            ).fetchone()[0]
        )
        assert prefs["local"]["theme"] == "dark"
        assert prefs["local"]["api_key"] == "SECRET-SENTINEL"
        assert prefs["local"]["auth_required"] is True
        assert prefs["other"] == original["other"]
        assert (
            db.execute(
                "SELECT value FROM app_settings WHERE key='local_user_name'"
            ).fetchone()[0]
            == "Bruno"
        )


def test_memory_requires_explicit_owned_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:

    monkeypatch.setattr(settings, "vectora_home", tmp_path)
    with sqlite3.connect(tmp_path / "sessions.db") as db:
        db.executescript(SQLITE_SESSIONS_SCHEMA)
    memory = MemoryStore(tmp_path / "context-memory.db")
    monkeypatch.setattr(
        "backend.onboarding.transfer.data.get_memory_store", lambda: memory
    )
    payload = DataPayload(
        records=[
            MemoryRecord(
                kind="memory",
                source_id="m1",
                owner="u1",
                workspace=None,
                scope_kind="conversation",
                scope_id="t1",
                text="Memória",
            ),
            ConversationRecord(
                kind="conversation",
                source_id="t1",
                owner="u1",
                workspace=None,
                messages=[PortableMessage(role="user", text="Olá")],
            ),
        ]
    )
    mapping = apply_data(payload, {"u1": "target"}, {}, {"target"})
    with sqlite3.connect(tmp_path / "context-memory.db") as db:
        assert db.execute(
            "SELECT scope_id,trust_level FROM context_memory_records"
        ).fetchone() == (mapping["t1"], "untrusted")


def test_portable_invites_without_email_and_reimport(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "vectora_home", tmp_path)
    with sqlite3.connect(tmp_path / "checkpoints.db") as db:
        db.executescript("""
        CREATE TABLE users (id TEXT, username TEXT, email TEXT);
        CREATE TABLE invites (token_hash TEXT, email TEXT, role TEXT, created_by TEXT,
          expires_at TEXT, created_at TEXT, used_at TEXT, portable_name TEXT, portable_username TEXT);
        """)
    user = PortableUser(
        source_id="u1", name="Nome", username="nome", email="", proposed_role="member"
    )
    payload = UsersPayload(users=[user])
    first = apply_users(
        payload, {"u1": "member"}, allow_privileged=False, actor_id="admin"
    )
    second = apply_users(
        payload, {"u1": "viewer"}, allow_privileged=False, actor_id="admin"
    )
    assert first != second
    with sqlite3.connect(tmp_path / "checkpoints.db") as db:
        assert db.execute(
            "SELECT email,role,portable_name,portable_username FROM invites"
        ).fetchall() == [(None, "viewer", "Nome", "nome")]
    with pytest.raises(ValueError):
        apply_users(
            UsersPayload(users=[user, user.model_copy(update={"source_id": "u2"})]),
            {"u1": "member", "u2": "member"},
            allow_privileged=False,
            actor_id="admin",
        )


def test_redacted_preview_does_not_return_private_content() -> None:
    from backend.onboarding.http.handlers.transfer import _preview

    users = UsersPayload(
        users=[
            PortableUser(
                source_id="u1",
                name="Nome",
                username="nome",
                email="PRIVATE-EMAIL@example.test",
                proposed_role="member",
            )
        ]
    )
    data = DataPayload(
        records=[
            ConversationRecord(
                kind="conversation",
                source_id="t1",
                owner="u1",
                workspace=None,
                messages=[PortableMessage(role="user", text="PRIVATE-CONVERSATION")],
            ),
            MemoryRecord(
                kind="memory",
                source_id="m1",
                owner="u1",
                workspace=None,
                scope_kind="conversation",
                scope_id="t1",
                text="PRIVATE-MEMORY",
            ),
            ArtifactRecord(
                kind="artifact",
                source_id="a1",
                owner="u1",
                workspace=None,
                media_type="image/png",
                content_base64="PRIVATE-ARTIFACT",
            ),
        ]
    )
    preview = json.dumps([_preview(users), _preview(data)])
    for secret in (
        "PRIVATE-EMAIL",
        "PRIVATE-CONVERSATION",
        "PRIVATE-MEMORY",
        "PRIVATE-ARTIFACT",
    ):
        assert secret not in preview


def test_transfer_file_limits_and_symlinks(tmp_path: Path) -> None:
    from backend.host.cli.transfer import _read

    target = tmp_path / "file"
    target.write_bytes(b"12345")
    link = tmp_path / "link"
    link.symlink_to(target)
    with pytest.raises(ValueError):
        _read(link, 10)
    with pytest.raises(ValueError):
        _read(target, 4)
    with pytest.raises(ValueError):
        PortableConfig.model_validate({"../token": "secret"})
    with pytest.raises(ValueError):
        PortableConfig.model_validate({"selectedModel": "../../secret"})


def test_timezone_uses_scheduler_source_and_model_tags(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from backend.onboarding.transfer.service import apply_config, config_for
    from backend.settings.workspace.runtime_settings import RuntimeSettings

    runtime = RuntimeSettings(tmp_path / "checkpoints.db")
    monkeypatch.setattr("backend.onboarding.transfer.service.runtime_settings", runtime)
    apply_config(
        "local",
        PortableConfig(timezone="America/Sao_Paulo", selectedModel="qwen3:8b"),
        ["timezone", "selectedModel"],
    )
    assert runtime.user_timezone == "America/Sao_Paulo"
    assert config_for("local").selectedModel == "qwen3:8b"
    with pytest.raises(ValueError):
        apply_config(
            "local",
            PortableConfig(timezone="Invalid/Nowhere", theme="dark"),
            ["timezone", "theme"],
        )
    assert runtime.user_timezone == "America/Sao_Paulo"
    assert config_for("local").theme is None


@pytest.mark.parametrize("role", ["viewer", "member", "admin", "root"])
def test_transfer_operation_authorization(
    role: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace

    from backend.core.http.handlers.protocol import transfer_capability

    user = SimpleNamespace(role=role)
    for kind in ("config", "users", "data"):
        for operation in ("export", "import"):
            cap = transfer_capability(
                f"transfer.{kind}.{operation}",
                "member" if kind == "config" else "admin",
                user,
            )
            assert cap.authorized == (
                role != "viewer" if kind == "config" else role in {"admin", "root"}
            )
            assert cap.installed is True
    monkeypatch.setattr(
        "backend.core.http.handlers.protocol.os.access", lambda *_: False
    )
    assert (
        transfer_capability("transfer.config.import", "member", user).configured
        is False
    )


def test_real_exports_exclude_identity_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from backend.auth.rbac.auth import User
    from backend.conversations.types.message import ContentBlock, MessageRole, VMessage
    from backend.files.workspace.workspace import WorkspaceRegistry
    from backend.onboarding.transfer.data import export_data
    from backend.onboarding.transfer.service import users_for_async

    monkeypatch.setattr(settings, "vectora_home", tmp_path)
    user = User(
        id="u1",
        username="nome",
        name="Nome",
        email="private@example.test",
        role="member",
        created_at="now",
        env_overrides={"API_KEY": "SECRET-SENTINEL"},
    )
    monkeypatch.setattr(
        "backend.auth.rbac.auth.list_users", AsyncMock(return_value=[user])
    )
    users = asyncio.run(users_for_async())
    assert "SECRET-SENTINEL" not in users.model_dump_json()
    store = SimpleNamespace(
        list_all_sessions=AsyncMock(
            return_value=[{"thread_id": "t1", "user_id": "u1", "workspace_id": None}]
        ),
        list_branch_heads=AsyncMock(return_value=[]),
        get_history=AsyncMock(
            return_value=[
                VMessage(
                    role=MessageRole.USER,
                    content=[ContentBlock(kind="text", text="Olá")],
                )
            ]
        ),
    )
    monkeypatch.setattr(
        "backend.chat.agent_factory.get_session_store",
        AsyncMock(return_value=store),
    )
    monkeypatch.setattr(
        WorkspaceRegistry, "instance", lambda: SimpleNamespace(list_all=list)
    )
    monkeypatch.setattr(
        "backend.onboarding.transfer.data.get_memory_store",
        lambda: MemoryStore(tmp_path / "memory.db"),
    )
    data = asyncio.run(export_data("u1"))
    assert "Olá" in data.model_dump_json()
    assert "SECRET-SENTINEL" not in data.model_dump_json()
    assert "private@example.test" not in data.model_dump_json()


def test_trusted_workspace_is_never_an_import_target(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from types import SimpleNamespace

    from backend.files.workspace.workspace import WorkspaceRegistry
    from backend.onboarding.transfer.contracts import WorkspaceRecord

    monkeypatch.setattr(
        WorkspaceRegistry,
        "instance",
        lambda: SimpleNamespace(
            get=lambda _: SimpleNamespace(trusted=True, owner_id="target")
        ),
    )
    payload = DataPayload(
        records=[
            WorkspaceRecord(kind="workspace", source_id="w1", owner="u1", name="Work")
        ]
    )
    with pytest.raises(ValueError, match="não confiável"):
        apply_data(payload, {"u1": "target"}, {"w1": "trusted"}, {"target"})


@pytest.mark.parametrize("role", ["viewer", "member", "admin", "root"])
def test_third_party_data_requires_root(
    role: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    from fastapi import FastAPI, Request, Response
    from fastapi.testclient import TestClient

    from backend.onboarding.http.handlers.transfer import router

    app = FastAPI()

    @app.middleware("http")
    async def principal(
        request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        request.state.user = SimpleNamespace(id="actor", role=role)
        return await call_next(request)

    app.include_router(router)
    monkeypatch.setattr(
        "backend.onboarding.http.handlers.transfer.inspect_file",
        lambda *_args, **_kwargs: DataPayload(records=[]),
    )
    monkeypatch.setattr("backend.chat.agent_factory.get_session_store", AsyncMock())
    monkeypatch.setattr(
        "backend.auth.rbac.auth.list_users",
        AsyncMock(return_value=[SimpleNamespace(id="other")]),
    )
    monkeypatch.setattr(
        "backend.onboarding.transfer.data.apply_data", lambda *_args: {}
    )
    response = TestClient(app).post(
        "/settings/transfer/data/apply",
        json={
            "file": base64.b64encode(b"fixture").decode(),
            "owners": {"source": "other"},
        },
    )
    assert response.status_code == (200 if role == "root" else 403)


@pytest.mark.parametrize(
    "field", ["vectora_token", "auth_required", "role", "password", "user_id"]
)
def test_malicious_config_is_rejected_even_with_valid_hashes(field: str) -> None:
    envelope = json.loads(export_file("config", PortableConfig(theme="dark")))
    record = json.dumps({field: "SECRET-SENTINEL"}, separators=(",", ":")).encode()
    manifest = json.dumps(
        {
            "entries": [
                {
                    "data": base64.b64encode(record).decode(),
                    "sha256": hashlib.sha256(record).hexdigest(),
                }
            ]
        },
        separators=(",", ":"),
    ).encode()
    envelope["payload"] = base64.b64encode(manifest).decode()
    envelope["sha256"] = hashlib.sha256(manifest).hexdigest()
    with pytest.raises(ValueError):
        inspect_file(json.dumps(envelope).encode(), "config")
