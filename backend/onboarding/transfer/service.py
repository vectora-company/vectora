"""Aplicação dos contratos portáteis aos serviços de configuração e identidade."""

import sqlite3
import uuid
from datetime import UTC, datetime

from pydantic import JsonValue

from backend.onboarding.transfer.contracts import (
    PortableConfig,
    PortableUser,
    UsersPayload,
)
from backend.settings import settings
from backend.settings.workspace.runtime_settings import runtime_settings


def config_for(user_id: str) -> PortableConfig:
    prefs = runtime_settings.get_frontend_prefs(user_id)
    fields = PortableConfig.model_fields
    valid: dict[str, JsonValue] = {}
    for key in fields:
        if key == "timezone":
            continue
        if key in prefs:
            try:
                PortableConfig.model_validate({key: prefs[key]})
            except ValueError as exc:
                if prefs[key] is None or prefs[key] == "":
                    continue
                raise ValueError(f"Preferência {key} não pode ser exportada.") from exc
            valid[key] = prefs[key]
    if runtime_settings.user_timezone:
        valid["timezone"] = runtime_settings.user_timezone
    return PortableConfig.model_validate(valid)


def apply_config(
    user_id: str, config: PortableConfig, selected: list[str]
) -> PortableConfig:
    values = config.model_dump(exclude_none=True)
    if len(set(selected)) != len(selected) or not set(selected) <= values.keys():
        raise ValueError("Seleção de configurações inválida.")
    changes = {key: values[key] for key in selected}
    changes.pop("timezone", None)
    timezone = config.timezone if "timezone" in selected else None
    if timezone is not None:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            ZoneInfo(timezone)
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise ValueError("Fuso horário desconhecido.") from exc
    runtime_settings.set_frontend_prefs(user_id, changes, global_timezone=timezone)
    return config_for(user_id)


async def users_for_async() -> UsersPayload:
    from backend.auth.rbac.auth import list_users

    users = await list_users()
    return UsersPayload(
        users=[
            PortableUser(
                source_id=u.id,
                name=u.name or u.username,
                username=u.username,
                email=u.email,
                proposed_role=u.role,
            )
            for u in users
        ]
    )


def apply_users(
    users: UsersPayload, roles: dict[str, str], *, allow_privileged: bool, actor_id: str
) -> dict[str, str]:
    """Cria convites vinculados ao e-mail. O destinatário escolhe a própria senha."""
    import hashlib
    import secrets
    from datetime import timedelta

    ids = [user.source_id for user in users.users]
    if len(set(ids)) != len(ids) or not set(roles) <= set(ids) or not roles:
        raise ValueError("Seleção de usuários inválida.")
    if any(
        role not in {"viewer", "member", "admin", "root"} for role in roles.values()
    ):
        raise ValueError("Papel inválido.")
    if not allow_privileged and any(
        role in {"admin", "root"} for role in roles.values()
    ):
        raise ValueError("Papel privilegiado exige autorização root.")
    selected = [user for user in users.users if user.source_id in roles]
    usernames = [user.username.casefold() for user in selected]
    emails = [user.email.strip().casefold() for user in selected if user.email.strip()]
    if len(set(usernames)) != len(usernames) or len(set(emails)) != len(emails):
        raise ValueError("Username ou e-mail duplicado no arquivo.")
    tokens: dict[str, str] = {}
    now = datetime.now(UTC)
    with sqlite3.connect(settings.vectora_home / "checkpoints.db", timeout=30) as db:
        db.execute("BEGIN IMMEDIATE")
        for user in users.users:
            if user.source_id not in roles:
                continue
            email = user.email.strip().lower()
            if email and "@" not in email:
                raise ValueError("E-mail inválido.")
            if db.execute(
                "SELECT 1 FROM users WHERE lower(username) = lower(?) OR (? != '' AND lower(email) = ?)",
                (user.username, email, email),
            ).fetchone():
                raise ValueError(
                    "Conflito de username ou e-mail. Exclua o registro da seleção."
                )
            db.execute(
                "DELETE FROM invites WHERE used_at IS NULL AND portable_username IS NOT NULL "
                "AND (lower(portable_username) = lower(?) OR (? != '' AND lower(email) = ?))",
                (user.username, email, email),
            )
            token = secrets.token_hex(32)
            db.execute(
                "INSERT INTO invites (token_hash,email,role,created_by,expires_at,created_at,portable_name,portable_username) VALUES (?,?,?,?,?,?,?,?)",
                (
                    hashlib.sha256(token.encode()).hexdigest(),
                    email or None,
                    roles[user.source_id],
                    actor_id,
                    (now + timedelta(hours=24)).isoformat(),
                    now.isoformat(),
                    user.name,
                    user.username,
                ),
            )
            tokens[user.source_id] = token
    return tokens
