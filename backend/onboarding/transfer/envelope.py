"""Envelope JSON limitado, autenticado quando criptografado, sem extração de arquivos."""

import base64
import hashlib
import json
import os
from typing import Annotated, Literal

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from pydantic import Field, JsonValue, ValidationError

from backend.core.version import get_build_version
from backend.onboarding.transfer.contracts import (
    Contract,
    DataPayload,
    Kind,
    PortableConfig,
    UsersPayload,
)

MAX_BYTES = 32 * 1024 * 1024
ITERATIONS = 600_000
Payload = PortableConfig | UsersPayload | DataPayload


class Envelope(Contract):
    kind: Kind
    format_version: Literal[1]
    schema_version: Literal[1]
    application_version: Annotated[str, Field(max_length=64)]
    encryption: Literal["none", "pbkdf2-aes256gcm"]
    salt: str
    nonce: str
    count: Annotated[int, Field(ge=0, le=10000)]
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    payload: str


def _pairs(pairs: list[tuple[str, JsonValue]]) -> dict[str, JsonValue]:
    result: dict[str, JsonValue] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Chave JSON duplicada.")
        result[key] = value
    return result


def _decode(value: str) -> bytes:
    return base64.b64decode(value, validate=True)


def _key(password: str, salt: bytes) -> bytes:
    if len(password.encode()) < 12:
        raise ValueError("A senha deve ter pelo menos 12 bytes.")
    return PBKDF2HMAC(
        algorithm=hashes.SHA256(), length=32, salt=salt, iterations=ITERATIONS
    ).derive(password.encode())


def _aad(kind: Kind) -> bytes:
    return f"vectora-transfer:1:1:{kind}".encode()


def _payload(kind: Kind, raw: JsonValue) -> Payload:
    if kind == "config":
        return PortableConfig.model_validate(raw)
    if kind == "users":
        return UsersPayload.model_validate(raw)
    return DataPayload.model_validate(raw)


def _count(payload: Payload) -> int:
    if isinstance(payload, UsersPayload):
        return len(payload.users)
    if isinstance(payload, DataPayload):
        return len(payload.records)
    return len(payload.model_dump(exclude_none=True))


def _entries(kind: Kind, payload: Payload) -> bytes:
    raw = payload.model_dump(mode="json", exclude_none=kind == "config")
    if kind == "config":
        records: list[JsonValue] = [{key: value} for key, value in raw.items()]
    elif kind == "users":
        records = [*raw["users"]]
    else:
        records = [*raw["records"]]
    entries = []
    for record in records:
        data = json.dumps(record, ensure_ascii=False, separators=(",", ":")).encode()
        entries.append(
            {
                "sha256": hashlib.sha256(data).hexdigest(),
                "data": base64.b64encode(data).decode(),
            }
        )
    return json.dumps({"entries": entries}, separators=(",", ":")).encode()


def _unpack(kind: Kind, body: bytes) -> JsonValue:
    manifest = json.loads(body, object_pairs_hook=_pairs)
    if (
        not isinstance(manifest, dict)
        or set(manifest) != {"entries"}
        or not isinstance(manifest["entries"], list)
        or len(manifest["entries"]) > 10000
    ):
        raise ValueError("Manifesto inválido.")
    records: list[JsonValue] = []
    for entry in manifest["entries"]:
        if not isinstance(entry, dict) or set(entry) != {"sha256", "data"}:
            raise ValueError("Entrada inválida.")
        data = _decode(entry["data"])
        if hashlib.sha256(data).hexdigest() != entry["sha256"]:
            raise ValueError("Hash de entrada inválido.")
        records.append(json.loads(data, object_pairs_hook=_pairs))
    if kind == "config":
        config: dict[str, JsonValue] = {}
        for record in records:
            if (
                not isinstance(record, dict)
                or len(record) != 1
                or config.keys() & record.keys()
            ):
                raise ValueError("Campo duplicado ou inválido.")
            config.update(record)
        return config
    return {"users" if kind == "users" else "records": records}


def export_file(
    kind: Kind,
    payload: Payload,
    *,
    password: str | None = None,
    app_version: str | None = None,
) -> bytes:
    validated = _payload(
        kind, payload.model_dump(mode="json", exclude_none=kind == "config")
    )
    if kind == "users" and password is None:
        raise ValueError("A migração de usuários exige criptografia.")
    body = _entries(kind, validated)
    salt = nonce = b""
    if password is not None:
        salt, nonce = os.urandom(16), os.urandom(12)
        body = AESGCM(_key(password, salt)).encrypt(nonce, body, _aad(kind))
    envelope = Envelope(
        kind=kind,
        format_version=1,
        schema_version=1,
        application_version=app_version or get_build_version(),
        encryption="pbkdf2-aes256gcm" if password is not None else "none",
        salt=base64.b64encode(salt).decode(),
        nonce=base64.b64encode(nonce).decode(),
        count=_count(validated),
        sha256=hashlib.sha256(body).hexdigest(),
        payload=base64.b64encode(body).decode(),
    )
    result = envelope.model_dump_json().encode()
    if len(result) > MAX_BYTES:
        raise ValueError("Arquivo excede o limite.")
    return result


def inspect_file(data: bytes, kind: Kind, *, password: str | None = None) -> Payload:
    if len(data) > MAX_BYTES:
        raise ValueError("Arquivo excede o limite.")
    try:
        envelope = Envelope.model_validate(json.loads(data, object_pairs_hook=_pairs))
        if envelope.kind != kind or (kind == "users" and envelope.encryption == "none"):
            raise ValueError("Tipo ou criptografia incompatível.")
        body = _decode(envelope.payload)
        if hashlib.sha256(body).hexdigest() != envelope.sha256:
            raise ValueError("Hash inválido.")
        salt, nonce = _decode(envelope.salt), _decode(envelope.nonce)
        if envelope.encryption != "none":
            if password is None or len(salt) != 16 or len(nonce) != 12:
                raise ValueError("Senha ou parâmetros inválidos.")
            body = AESGCM(_key(password, salt)).decrypt(nonce, body, _aad(kind))
        elif salt or nonce:
            raise ValueError("Parâmetros de criptografia inválidos.")
        payload = _payload(kind, _unpack(kind, body))
        if _count(payload) != envelope.count:
            raise ValueError("Contagem inválida.")
        return payload
    except (ValueError, ValidationError, TypeError, RecursionError) as exc:
        raise ValueError("Arquivo de transferência inválido.") from exc
    except Exception as exc:
        # A autenticação GCM não revela se a senha ou o conteúdo estava errado.
        from cryptography.exceptions import InvalidTag

        if isinstance(exc, InvalidTag):
            raise ValueError("Senha incorreta ou arquivo adulterado.") from exc
        raise
