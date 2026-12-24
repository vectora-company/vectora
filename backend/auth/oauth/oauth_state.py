"""State e PKCE dos fluxos OAuth locais."""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
from collections import OrderedDict
from dataclasses import dataclass
from threading import Lock
from typing import Final

STATE_TTL_SECONDS: Final = 300.0
_MAX_PENDING: Final = 1024
_MAX_PENDING_PER_USER: Final = 32


class OAuthStateError(Exception):
    """O state é inválido, expirou ou pertence a outra integração."""


class OAuthStateCapacityError(OAuthStateError):
    """O limite de transações pendentes foi atingido."""


@dataclass(frozen=True, slots=True)
class OAuthTransaction:
    user_id: str
    provider: str
    code_verifier: str
    expires_at: float


_states: OrderedDict[str, OAuthTransaction] | None = None
_states_lock = Lock()


def _now(now: float | None) -> float:
    return time.monotonic() if now is None else now


def _base64url(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def begin(user_id: str, provider: str, *, now: float | None = None) -> tuple[str, str]:
    """Abre uma transação e devolve state e desafio PKCE S256."""
    global _states
    timestamp = _now(now)
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(32)
    challenge = _base64url(hashlib.sha256(verifier.encode("ascii")).digest())
    with _states_lock:
        if _states is None:
            _states = OrderedDict()
        for key, transaction in list(_states.items()):
            if transaction.expires_at <= timestamp:
                del _states[key]
        if (
            len(_states) >= _MAX_PENDING
            or sum(transaction.user_id == user_id for transaction in _states.values())
            >= _MAX_PENDING_PER_USER
        ):
            raise OAuthStateCapacityError("limite de transações OAuth atingido")
        _states[state] = OAuthTransaction(
            user_id, provider, verifier, timestamp + STATE_TTL_SECONDS
        )
    return state, challenge


def consume(state: str, provider: str, *, now: float | None = None) -> OAuthTransaction:
    """Consome uma única vez o state do provedor esperado."""
    timestamp = _now(now)
    with _states_lock:
        if _states is None:
            raise OAuthStateError("state inválido, expirado ou já usado")
        transaction = _states.get(state)
        if transaction is None:
            raise OAuthStateError("state inválido, expirado ou já usado")
        if transaction.expires_at <= timestamp:
            del _states[state]
            raise OAuthStateError("state inválido, expirado ou já usado")
        if transaction.provider != provider:
            raise OAuthStateError("state inválido, expirado ou já usado")
        del _states[state]
        return transaction
