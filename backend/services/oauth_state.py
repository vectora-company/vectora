"""Transações OAuth locais apoiadas pelo contrato da Engine."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from threading import Lock
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from vectora_engine import OAuthStates  # ty: ignore[import-not-found]

STATE_TTL_SECONDS: Final = 300.0
_MAX_PENDING: Final = 1024


class OAuthStateError(Exception):
    """O state é inválido, expirou ou pertence a outra integração."""


@dataclass(frozen=True, slots=True)
class OAuthTransaction:
    user_id: str
    provider: str
    code_verifier: str
    expires_at: float


_states: OAuthStates | None = None
_states_lock = Lock()


def _store() -> OAuthStates:
    global _states
    with _states_lock:
        if _states is None:
            from vectora_engine import OAuthStates  # ty: ignore[import-not-found]

            _states = OAuthStates(int(STATE_TTL_SECONDS * 1000), _MAX_PENDING)
        return _states


def _clock(now: float | None) -> int:
    return int((time.monotonic() if now is None else now) * 1000)


def begin(user_id: str, provider: str, *, now: float | None = None) -> tuple[str, str]:
    """Abre uma transação e devolve state e desafio PKCE."""
    return _store().begin(user_id, provider, _clock(now))


def consume(state: str, provider: str, *, now: float | None = None) -> OAuthTransaction:
    """Consome a transação uma única vez para o provedor esperado."""
    try:
        payload = json.loads(_store().consume(state, provider, _clock(now)))
    except RuntimeError as exc:
        raise OAuthStateError("state inválido, expirado ou já usado") from exc
    return OAuthTransaction(
        user_id=payload["user_id"],
        provider=payload["provider"],
        code_verifier=payload["code_verifier"],
        expires_at=payload["expires_at_ms"] / 1000,
    )
