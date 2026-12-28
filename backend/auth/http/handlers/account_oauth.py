"""Login smart com GitHub/Google pela conta Vectora (Services).

Endpoints (públicos via prefixo ``/auth/``, mesmo tratamento do signin):

- ``GET /auth/oauth/providers`` — provedores configurados no Services;
  falha ou Services desligado devolve lista vazia e a tela esconde os
  botões sem quebrar o login por e-mail e senha.
- ``POST /auth/oauth/{provider}/start`` — gera o verificador, manda só o
  SHA-256 dele (``claimHash``) ao Services e devolve a URL de autorização
  para o frontend abrir no navegador do sistema.
- ``POST /auth/oauth/{provider}/result/{state}`` — polling do resgate
  único: 202 enquanto o usuário não conclui no navegador; 200 com a
  sessão local já gravada em cookies httpOnly (a mesma do e-mail/senha).

O backend é o cliente do Services neste fluxo (mesmo padrão do OAuth de
integrações): o verificador e os tokens da conta nunca chegam ao
renderer. O ``vectora_token`` é persistido pelo mecanismo de licença
existente (``config.toml [license]``) e a sessão da conta em
``config.toml [account]``, via ``write_config_section``.

Sem ``returnTo``: a conclusão é detectada por polling, então o fluxo
funciona igual no Electron e no navegador, sem depender de deep link
registrado ou de porta de loopback livre.
"""

from __future__ import annotations

import hashlib
import logging
import os
import secrets
import time
from dataclasses import dataclass

import httpx
from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from backend.core.types.contracts import JsonObject
from backend.host.availability import require_services, services_enabled

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth/oauth", tags=["auth"])

_PROVIDERS = ("github", "google")
_HTTP_TIMEOUT = 10.0
_DEFAULT_TTL = 300.0


@dataclass
class _PendingFlow:
    provider: str
    verifier: str
    invite_token: str
    expires_at: float  # time.monotonic()


# Fluxos aguardando conclusão no navegador, por state do Services.
_pending: dict[str, _PendingFlow] = {}


def _services_base() -> str:
    return os.getenv(
        "VECTORA_OAUTH_BROKER_URL", "https://services.vectora.company"
    ).rstrip("/")


def _error(status: int, code: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": code})


def _prune_pending() -> None:
    now = time.monotonic()
    for state in [s for s, flow in _pending.items() if flow.expires_at <= now]:
        del _pending[state]


class StartBody(BaseModel):
    country: str | None = None
    invite_token: str = ""


@router.get("/providers")
async def oauth_providers() -> JsonObject:
    """Provedores configurados; indisponibilidade vira lista vazia."""
    if not services_enabled():
        return {"providers": []}
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.get(f"{_services_base()}/auth/oauth/providers")
    except httpx.HTTPError as exc:
        logger.warning("account-oauth/providers: Services indisponível — %s", exc)
        return {"providers": []}
    if resp.status_code != 200:
        logger.warning(
            "account-oauth/providers: Services respondeu %s", resp.status_code
        )
        return {"providers": []}
    try:
        data = resp.json()
    except ValueError:
        return {"providers": []}
    providers = data.get("providers") if isinstance(data, dict) else None
    if not isinstance(providers, list):
        return {"providers": []}
    return {"providers": [p for p in providers if p in _PROVIDERS]}


@router.post("/{provider}/start", dependencies=[Depends(require_services)])
async def oauth_start(provider: str, body: StartBody) -> Response:
    """Inicia o fluxo e devolve a URL de autorização do provedor."""
    if provider not in _PROVIDERS:
        return _error(404, "provider_not_supported")

    # 64 bytes em base64url = 86 caracteres de [A-Za-z0-9_-]; só o hash
    # sai daqui, o verificador fica guardado para o resgate único.
    verifier = secrets.token_urlsafe(64)
    claim_hash = hashlib.sha256(verifier.encode()).hexdigest()
    payload: JsonObject = {"claimHash": claim_hash}
    country = (body.country or "").strip().upper()
    if country:
        payload["country"] = country

    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.post(
                f"{_services_base()}/auth/oauth/{provider}/start", json=payload
            )
    except httpx.HTTPError as exc:
        logger.warning("account-oauth/start: Services indisponível — %s", exc)
        return _error(503, "provider_unavailable")

    data = _json_object(resp)
    if resp.status_code != 200:
        return _error(resp.status_code, _error_code(data, "login_failed"))

    state = str(data.get("state") or "")
    authorization_url = str(data.get("authorizationUrl") or "")
    if not state or not authorization_url:
        logger.warning("account-oauth/start: resposta sem state/URL")
        return _error(502, "provider_unavailable")
    expires_in = data.get("expiresIn")
    ttl = float(expires_in) if isinstance(expires_in, (int, float)) else _DEFAULT_TTL

    _prune_pending()
    _pending[state] = _PendingFlow(
        provider=provider,
        verifier=verifier,
        invite_token=body.invite_token.strip(),
        expires_at=time.monotonic() + ttl,
    )
    return JSONResponse(
        content={
            "state": state,
            "authorizationUrl": authorization_url,
            "expiresIn": ttl,
        }
    )


@router.post("/{provider}/result/{state}", dependencies=[Depends(require_services)])
async def oauth_result(provider: str, state: str) -> Response:
    """Polling do resgate: 202 pendente, 200 entra, erro é terminal."""
    _prune_pending()
    flow = _pending.get(state)
    if flow is None or flow.provider != provider:
        return _error(404, "invalid_transaction")

    try:
        async with httpx.AsyncClient(timeout=_HTTP_TIMEOUT) as client:
            resp = await client.post(
                f"{_services_base()}/auth/oauth/{provider}/result/{state}",
                json={"verifier": flow.verifier},
            )
    except httpx.HTTPError as exc:
        # Falha transitória de rede não encerra o fluxo: o polling do
        # frontend tenta de novo até o tempo limite dele.
        logger.warning("account-oauth/result: Services indisponível — %s", exc)
        return _error(502, "provider_unavailable")

    if resp.status_code == 202:
        return JSONResponse(status_code=202, content={"status": "pending"})

    data = _json_object(resp)
    if resp.status_code != 200:
        # Erro terminal do Services (negado, e-mail não verificado etc.):
        # o resgate é único, não adianta continuar o polling.
        del _pending[state]
        return _error(resp.status_code, _error_code(data, "login_failed"))

    del _pending[state]
    return await _complete_login(provider, flow, data)


async def _complete_login(
    provider: str, flow: _PendingFlow, data: JsonObject
) -> Response:
    """Aplica as regras da instância e grava a sessão local."""
    from backend.auth.http.handlers.auth import _set_auth_cookies, _token_exp
    from backend.auth.rbac import auth as auth_svc
    from backend.host.http.schemas import UserResponse

    user_data = data.get("user")
    if not isinstance(user_data, dict):
        return _error(502, "login_failed")
    email = str(user_data.get("email") or "").strip().lower()
    if not email or "@" not in email:
        return _error(400, "email_unavailable")
    if user_data.get("email_verified") is not True:
        return _error(400, "email_not_verified")
    full_name = str(user_data.get("full_name") or "").strip()
    avatar_url = str(user_data.get("avatar_url") or "").strip()
    if avatar_url and not avatar_url.startswith(("https://", "http://")):
        avatar_url = ""

    # Smart dentro das regras da instância: quem já tem conta entra;
    # cadastro novo só no primeiro acesso, com convite válido ou com o
    # cadastro público habilitado pelo administrador. Conta externa sem
    # acesso não fura o cadastro fechado nem conecta a licença dela.
    existing = await auth_svc.get_user_by_email(email)
    invite_role = None
    if existing is None and await auth_svc.has_users():
        from backend.settings import settings

        if flow.invite_token:
            invite = await auth_svc.validate_invite(flow.invite_token)
            if invite is None or (
                invite["email"] and invite["email"].strip().lower() != email
            ):
                return _error(403, "account_not_invited")
            invite_role = invite["role"]
        elif not getattr(settings, "allow_public_signup", False):
            return _error(403, "account_not_invited")

    user, access_token, refresh_token = await auth_svc.provision_or_login_sso(
        email, name=full_name, avatar_url=avatar_url, role=invite_role
    )
    if existing is None and flow.invite_token and invite_role is not None:
        await auth_svc.consume_invite(flow.invite_token, user.id)

    await _persist_account_tokens(provider, data, user_data)

    result = JSONResponse(
        content={
            "provider": provider,
            "created": bool(data.get("created")),
            "linked": bool(data.get("linked")),
            "user": UserResponse.from_user(
                user, token_expires_at=_token_exp(access_token)
            ).model_dump(),
        }
    )
    _set_auth_cookies(result, access_token, refresh_token)
    return result


async def _persist_account_tokens(
    provider: str, data: JsonObject, user_data: JsonObject
) -> None:
    """Persiste vectora_token e sessão da conta nos mecanismos existentes."""
    from backend.onboarding.license import (
        LicenseError,
        clear_license_cache,
        validate_license_async,
        write_config_section,
        write_token_to_config,
    )

    vectora_token = str(data.get("vectora_token") or "").strip()
    if vectora_token:
        os.environ["VECTORA_TOKEN"] = vectora_token
        write_token_to_config(vectora_token)
        clear_license_cache()
        try:
            await validate_license_async(force=True)
        except LicenseError as exc:
            # Login já concluído; licença inválida aparece no banner/status,
            # não desfaz a sessão de quem acabou de entrar.
            logger.warning("account-oauth: licença não validou — %s", exc)

    session_token = str(data.get("session_token") or "").strip()
    if session_token:
        write_config_section(
            "account",
            {
                "provider": provider,
                "session_token": session_token,
                "session_expires_at": str(data.get("expires_at") or ""),
                "user_id": str(user_data.get("id") or ""),
                "email": str(user_data.get("email") or ""),
            },
        )


def _json_object(resp: httpx.Response) -> JsonObject:
    try:
        data = resp.json()
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _error_code(data: JsonObject, fallback: str) -> str:
    code = data.get("error")
    return code if isinstance(code, str) and code else fallback
