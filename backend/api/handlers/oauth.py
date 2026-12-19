"""Handler de OAuth e registry de integrações externas.

Endpoints de API Key:
    GET  /integrations                  — lista integrações com status (conectado/não)
    POST /integrations/{id}/verify      — testa se a API key configurada é válida

Endpoints de OAuth — GitHub (via GitHub App) + GitLab/Google/Slack (via OAuth App clássico):
    GET  /auth/{provider}               — inicia o fluxo de autorização
    GET  /auth/{provider}/callback      — callback, salva token
    GET  /auth/{provider}/status        — {connected: bool, ...}
    DELETE /auth/{provider}             — desconecta

GitHub usa GitHub App (não OAuth App clássico, deprecado pelo GitHub pra
integrações novas) — mesmos endpoints `login/oauth/authorize` e
`login/oauth/access_token`, então o código de troca `code → token` é
idêntico ao de um OAuth App. Só muda o cadastro: registre um GitHub App
em https://github.com/settings/apps/new com "Request user authorization
(OAuth) during installation" marcado, e desmarque a expiração de 8h do
token do usuário em "Optional features" (senão o token expira e precisa
de refresh, não implementado aqui) — GITHUB_OAUTH_CLIENT_ID/SECRET vêm
das credenciais desse GitHub App.

Os client IDs e secrets dos providers são mantidos pelo Worker services. O
backend local usa um verificador aleatório por conexão para consumir o resultado
one-shot; as variáveis dos providers
abaixo só permanecem como fallback de compatibilidade para instalações antigas.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import secrets
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from backend.services import oauth_state
from backend.services.availability import require_services, services_enabled
from backend.services.integration_validation import is_oauth_validated
from backend.services.oauth_products import oauth_products
from backend.settings import settings
from backend.vtypes.api import Integration
from backend.vtypes.contracts import JsonObject

if TYPE_CHECKING:
    from backend.rbac.auth import User

logger = logging.getLogger(__name__)

router = APIRouter(tags=["oauth"])

_GATEWAY_TOKEN_PATH = settings.vectora_home / "gateway_token"
_BROKER_STATE_TTL: float = 300.0
_BROKER_PROVIDER_SUCCESS_CACHE_TTL: float = 60.0


_BROKER_PROVIDERS = frozenset(
    {"github", "gitlab", "google", "slack", "discord"}
    | {product["id"] for product in oauth_products()}
)
_OAUTH_TOKEN_VARIABLES = {
    "slack": "SLACK_USER_TOKEN",
    "discord": "DISCORD_OAUTH_TOKEN",
    "linear": "LINEAR_OAUTH_TOKEN",
    "asana": "ASANA_OAUTH_TOKEN",
    "jira": "JIRA_OAUTH_TOKEN",
    "notion": "NOTION_OAUTH_TOKEN",
}


def _oauth_token_variable(provider: str) -> str:
    """Separa tokens OAuth de chaves manuais e tokens de bot."""
    return _OAUTH_TOKEN_VARIABLES.get(provider, _REGISTRY_BY_ID[provider]["env_var"])


_broker_provider_cache: tuple[float, set[str]] | None = None


@dataclass
class IntegrationJob:
    user_id: str
    provider: str
    expires_at: float
    status: str = "pending"
    task: asyncio.Task[None] | None = None


_integration_jobs: dict[str, IntegrationJob] = {}


def _broker_url() -> str:
    if not services_enabled():
        return ""
    return os.getenv(
        "VECTORA_OAUTH_BROKER_URL", "https://services.vectora.company"
    ).rstrip("/")


def _local_oauth_fallback_enabled() -> bool:
    return os.getenv("VECTORA_ALLOW_LOCAL_OAUTH_FALLBACK", "").lower() in {
        "1",
        "true",
        "yes",
    }


async def _broker_providers() -> set[str]:
    global _broker_provider_cache
    url = _broker_url()
    if not url:
        return set()
    now = time.monotonic()
    if _broker_provider_cache and now < _broker_provider_cache[0]:
        return set(_broker_provider_cache[1])
    import httpx

    try:
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.get(f"{url}/oauth/integrations/providers")
        if response.is_success:
            providers = set(response.json().get("providers", [])) & _BROKER_PROVIDERS
            _broker_provider_cache = (
                now + _BROKER_PROVIDER_SUCCESS_CACHE_TTL,
                providers,
            )
            return providers
    except (httpx.HTTPError, ValueError, TypeError):
        logger.warning("Falha ao consultar provedores OAuth")
    return set()


async def _poll_integration(state: str, verifier: str, job: IntegrationJob) -> None:
    import httpx

    from backend.rbac import auth as auth_svc

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            while time.monotonic() < job.expires_at:
                try:
                    response = await client.post(
                        f"{_broker_url()}/oauth/integrations/{job.provider}/result/{state}",
                        json={"verifier": verifier},
                    )
                except httpx.RequestError:
                    await asyncio.sleep(2)
                    continue
                if response.status_code == 202:
                    await asyncio.sleep(2)
                    continue
                if not response.is_success:
                    job.status = "error"
                    return
                payload = response.json()
                token = payload.get("accessToken")
                if (
                    payload.get("provider") != job.provider
                    or not isinstance(token, str)
                    or not token
                ):
                    job.status = "error"
                    return
                await auth_svc.set_env_override(
                    job.user_id,
                    _oauth_token_variable(job.provider),
                    token,
                    source="oauth",
                )
                refresh = payload.get("refreshToken")
                if job.provider != "google":
                    prefix = _oauth_token_variable(job.provider).removesuffix("_TOKEN")
                    await auth_svc.delete_env_override(
                        job.user_id, prefix + "_REFRESH_TOKEN"
                    )
                    await auth_svc.delete_env_override(
                        job.user_id, prefix + "_EXPIRES_AT"
                    )
                    if isinstance(refresh, str) and refresh:
                        await auth_svc.set_env_override(
                            job.user_id,
                            prefix + "_REFRESH_TOKEN",
                            refresh,
                            source="oauth",
                        )
                    lifetime = payload.get("expiresIn")
                    if isinstance(lifetime, (int, float)) and lifetime > 0:
                        await auth_svc.set_env_override(
                            job.user_id,
                            prefix + "_EXPIRES_AT",
                            str(time.time() + lifetime),
                            source="oauth",
                        )
                if job.provider == "google":
                    if not isinstance(refresh, str) or not refresh:
                        await auth_svc.delete_env_override(
                            job.user_id, "GOOGLE_REFRESH_TOKEN"
                        )
                    await auth_svc.delete_env_override(
                        job.user_id, "GOOGLE_TOKEN_EXPIRES_AT"
                    )
                    lifetime = payload.get("expiresIn")
                    if isinstance(lifetime, (int, float)) and lifetime > 0:
                        await auth_svc.set_env_override(
                            job.user_id,
                            "GOOGLE_TOKEN_EXPIRES_AT",
                            str(time.time() + lifetime),
                            source="oauth",
                        )
                if job.provider == "google" and isinstance(refresh, str) and refresh:
                    await auth_svc.set_env_override(
                        job.user_id, "GOOGLE_REFRESH_TOKEN", refresh, source="oauth"
                    )
                job.status = "connected"
                return
        job.status = "expired"
    except Exception:
        logger.exception("Falha ao concluir conexão OAuth")
        job.status = "error"


async def _begin_integration(user_id: str, provider: str) -> tuple[str, str]:
    import httpx

    if provider not in _BROKER_PROVIDERS or not _broker_url():
        raise HTTPException(status_code=503, detail="Provedor OAuth indisponível")
    now = time.monotonic()
    for key, job in tuple(_integration_jobs.items()):
        if job.expires_at <= now and (job.task is None or job.task.done()):
            del _integration_jobs[key]
    if len(_integration_jobs) >= 1024:
        raise HTTPException(status_code=503, detail="Muitas conexões OAuth pendentes")
    verifier = secrets.token_urlsafe(32)
    claim_hash = hashlib.sha256(verifier.encode()).hexdigest()
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(
                f"{_broker_url()}/oauth/integrations/{provider}/start",
                json={"claimHash": claim_hash},
            )
        response.raise_for_status()
        data = response.json()
        state, url = data["state"], data["authorizationUrl"]
        if (
            not isinstance(state, str)
            or not isinstance(url, str)
            or not url.startswith("https://")
        ):
            raise ValueError("Resposta OAuth inválida")
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(
            status_code=503, detail="Não foi possível iniciar OAuth"
        ) from exc
    job = IntegrationJob(user_id, provider, now + _BROKER_STATE_TTL)
    _integration_jobs[state] = job
    job.task = asyncio.create_task(_poll_integration(state, verifier, job))
    return state, url


@router.post("/oauth/integrations/{provider}/start")
async def start_integration_oauth(provider: str, request: Request) -> JsonObject:
    state, url = await _begin_integration(_get_user(request).id, provider)
    return {"state": state, "authorizationUrl": url}


@router.get("/oauth/integrations/{provider}/status/{state}")
async def integration_oauth_status(
    provider: str, state: str, request: Request
) -> JsonObject:
    user = _get_user(request)
    job = _integration_jobs.get(state)
    if job is None or job.user_id != user.id or job.provider != provider:
        raise HTTPException(status_code=404, detail="Conexão OAuth não encontrada")
    return {"status": job.status}


async def _try_broker_start(request: Request, provider: str) -> RedirectResponse | None:
    if not _broker_url():
        if _local_oauth_fallback_enabled():
            return None
        raise HTTPException(status_code=503, detail="Serviços OAuth desabilitados")
    _, url = await _begin_integration(_get_user(request).id, provider)
    return RedirectResponse(url=url, status_code=302)


def _gateway_callback_url(
    provider: str,
    token_path: Path | None = None,
) -> str | None:
    """Retorna URL de callback via gateway se token disponível, ou None."""
    path = token_path if token_path is not None else _GATEWAY_TOKEN_PATH
    try:
        token = path.read_text().strip()
        if token:
            return f"https://{token}.vectora.chat/auth/{provider}/callback"
    except OSError:
        pass
    return None


# ---------------------------------------------------------------------------
# Registry de integrações
# ---------------------------------------------------------------------------

#: Todas as integrações suportadas — consumido pela UI e pelo endpoint /integrations.
#: kind="apikey" → apenas chave inserida manualmente pelo usuário.
#: kind="oauth"  → fluxo OAuth delegado; o token é salvo como env_override.
INTEGRATIONS_REGISTRY: list[Integration] = [
    {
        "id": "gemini",
        "name": "Google Gemini",
        "env_var": "GOOGLE_API_KEY",
        "kind": "apikey",
        "description": "Gemini 2.5 (Pro/Flash) — provider padrão da Vectora",
        "docs_url": "https://aistudio.google.com/app/apikey",
        "icon": "gemini",
    },
    {
        "id": "openai",
        "name": "OpenAI",
        "env_var": "OPENAI_API_KEY",
        "kind": "apikey",
        "description": "GPT-4.x, o3/o4-mini e embeddings",
        "docs_url": "https://platform.openai.com/api-keys",
        "icon": "openai",
    },
    {
        "id": "anthropic",
        "name": "Anthropic",
        "env_var": "ANTHROPIC_API_KEY",
        "kind": "apikey",
        "description": "Claude 4.x (Opus, Sonnet, Haiku)",
        "docs_url": "https://console.anthropic.com/settings/keys",
        "icon": "anthropic",
    },
    {
        "id": "cohere",
        "name": "Cohere",
        "env_var": "COHERE_API_KEY",
        "kind": "apikey",
        "description": "Command R+ (chat), embeddings e reranker semântico",
        "docs_url": "https://dashboard.cohere.com/api-keys",
        "icon": "cohere",
    },
    {
        "id": "tavily",
        "name": "Tavily",
        "env_var": "TAVILY_API_KEY",
        "kind": "apikey",
        "description": "Busca web com contexto para LLMs",
        "docs_url": "https://app.tavily.com/",
        "icon": "tavily",
    },
    {
        "id": "github",
        "name": "GitHub",
        "env_var": "GITHUB_TOKEN",
        # híbrido: aceita OAuth (delegado, via GitHub App — ver docstring do
        # módulo) OU um Personal Access Token colado manualmente. Ambos
        # gravam GITHUB_TOKEN nos env_overrides do user — o `gh` CLI e as
        # git tools leem essa env. Permite quem não quer registrar um
        # GitHub App usar só um PAT.
        "kind": "hybrid",
        "description": "Acesso a repositórios, PRs e issues (OAuth ou token)",
        "docs_url": "https://github.com/settings/tokens",
        "icon": "github",
        "oauth_scopes": ["repo", "user:email", "read:org"],
        # GITHUB_PERSONAL_ACCESS_TOKEN é a convenção do servidor MCP oficial
        # do GitHub (marketplace) — reconhecida aqui como alias pra "conectado"
        # não depender de saber qual dos dois nomes o usuário configurou.
        "env_var_aliases": ["GITHUB_PERSONAL_ACCESS_TOKEN"],
    },
    {
        "id": "gitlab",
        "name": "GitLab",
        "env_var": "GITLAB_TOKEN",
        "kind": "oauth",
        "description": "Repositórios, merge requests e pipelines do GitLab",
        "docs_url": "https://gitlab.com/-/profile/applications",
        "icon": "gitlab",
        "oauth_scopes": ["api", "read_repository", "write_repository", "read_user"],
    },
    {
        "id": "google",
        "name": "Google",
        "env_var": "GOOGLE_ACCESS_TOKEN",
        "kind": "oauth",
        "description": "Conta Google (base para Drive e Gmail)",
        "docs_url": "https://console.cloud.google.com/apis/credentials",
        "icon": "google",
        "oauth_scopes": ["openid", "email", "profile"],
    },
    {
        "id": "google-drive",
        "name": "Google Drive",
        "env_var": "GOOGLE_ACCESS_TOKEN",
        "kind": "oauth",
        "description": "Leitura e busca de arquivos no Google Drive",
        "docs_url": "https://console.cloud.google.com/apis/credentials",
        "icon": "google-drive",
        "parent": "google",
    },
    {
        "id": "gmail",
        "name": "Gmail",
        "env_var": "GOOGLE_ACCESS_TOKEN",
        "kind": "oauth",
        "description": "Leitura de emails recebidos no Gmail",
        "docs_url": "https://console.cloud.google.com/apis/credentials",
        "icon": "gmail",
        "parent": "google",
    },
    {
        # Socket Mode, não OAuth: a conexão WebSocket sai do processo pro
        # Slack, então não há endpoint público pra receber o callback nem
        # evento. Precisa dos dois tokens — o `xoxb-` autentica as chamadas
        # de API, o `xapp-` abre o socket.
        "id": "slack",
        "name": "Slack",
        "env_var": "SLACK_BOT_TOKEN",
        "kind": "apikey",
        "description": "Converse com a Vectora pelo Slack (Socket Mode)",
        "docs_url": "https://api.slack.com/apps",
        "icon": "slack",
        "setup_hint": "Crie um Slack App, habilite Socket Mode e gere os dois tokens: o de bot (xoxb-, em OAuth & Permissions) e o de app (xapp-, em Basic Information -> App-Level Tokens).",
        "extra_vars": ["SLACK_APP_TOKEN"],
    },
    {
        "id": "telegram",
        "name": "Telegram",
        "env_var": "TELEGRAM_BOT_TOKEN",
        "kind": "apikey",
        "description": "Converse com a Vectora pelo Telegram (bot próprio via @BotFather)",
        "docs_url": "https://core.telegram.org/bots/features#botfather",
        "icon": "telegram",
        "setup_hint": "No Telegram, fale com @BotFather, mande /newbot e cole aqui o token que ele devolver.",
    },
    {
        "id": "discord",
        "name": "Discord",
        "env_var": "DISCORD_BOT_TOKEN",
        "kind": "apikey",
        "description": "Converse com a Vectora pelo Discord (Application própria)",
        "docs_url": "https://discord.com/developers/applications",
        "icon": "discord",
        "setup_hint": "No Developer Portal: crie uma Application, aba Bot -> Reset Token pra copiar, e ligue o Message Content Intent (sem ele o bot recebe mensagens vazias). Depois convide o bot pro seu servidor.",
    },
    {
        # Caixa do próprio usuário (IMAP pra ler, SMTP pra responder) — sem
        # provider transacional no meio. `EMAIL_SMTP_HOST` é opcional: sem
        # ele o envio usa o mesmo host do IMAP.
        "id": "email-connect",
        "name": "Email",
        "env_var": "EMAIL_IMAP_PASSWORD",
        "kind": "apikey",
        "description": "Converse com a Vectora por email (IMAP + SMTP da sua caixa)",
        "docs_url": "https://support.google.com/accounts/answer/185833",
        "icon": "mail",
        "setup_hint": "Use uma senha de app do seu provedor (no Gmail exige 2FA ligada), nunca a senha da conta. Preencha host IMAP, usuário e senha; o host SMTP é opcional e assume o mesmo do IMAP.",
        "extra_vars": ["EMAIL_IMAP_HOST", "EMAIL_IMAP_USER", "EMAIL_SMTP_HOST"],
    },
    {
        # Self-hosted falando com self-hosted: a instância e o token são do
        # próprio usuário. Sem `HOME_ASSISTANT_URL` a integração nasceria
        # inutilizável — não há host padrão que dê pra assumir.
        "id": "home-assistant",
        "name": "Home Assistant",
        "env_var": "HOME_ASSISTANT_TOKEN",
        "kind": "apikey",
        "description": "Controle a casa (luzes, fechaduras, sensores) pelo chat",
        "docs_url": "https://www.home-assistant.io/docs/authentication/#your-account-profile",
        "icon": "home",
        "setup_hint": "No Home Assistant, abra seu perfil -> Security -> Long-Lived Access Tokens e crie um. Preencha também a URL da instância (ex.: http://homeassistant.local:8123).",
        "extra_vars": ["HOME_ASSISTANT_URL"],
    },
    {
        "id": "linear",
        "name": "Linear",
        "env_var": "LINEAR_API_KEY",
        "kind": "apikey",
        "description": "Issues e projetos do Linear",
        "docs_url": "https://linear.app/settings/api",
        "icon": "linear",
    },
    {
        "id": "jira",
        "name": "Jira",
        "env_var": "JIRA_API_TOKEN",
        "kind": "apikey",
        "description": "Issues e sprints do Jira (Atlassian)",
        "docs_url": "https://id.atlassian.com/manage-profile/security/api-tokens",
        "icon": "jira",
        "extra_vars": ["JIRA_BASE_URL", "JIRA_EMAIL"],
    },
    {
        "id": "notion",
        "name": "Notion",
        "env_var": "NOTION_API_KEY",
        "kind": "apikey",
        "description": "Páginas e databases do Notion",
        "docs_url": "https://www.notion.so/my-integrations",
        "icon": "notion",
    },
    {
        "id": "resend",
        "name": "Resend",
        "env_var": "RESEND_API_KEY",
        "kind": "apikey",
        "description": "Envio de emails transacionais via Resend",
        "docs_url": "https://resend.com/api-keys",
        "icon": "resend",
    },
    {
        "id": "sendgrid",
        "name": "SendGrid",
        "env_var": "SENDGRID_API_KEY",
        "kind": "apikey",
        "description": "Envio de emails e campanhas via SendGrid (Twilio)",
        "docs_url": "https://app.sendgrid.com/settings/api_keys",
        "icon": "sendgrid",
    },
    {
        "id": "openrouter",
        "name": "OpenRouter",
        "env_var": "OPENROUTER_API_KEY",
        "kind": "apikey",
        "description": "Acesso a centenas de modelos abertos e proprietários via OpenRouter",
        "docs_url": "https://openrouter.ai/keys",
        "icon": "openrouter",
    },
    {
        "id": "cloudflare",
        "name": "Cloudflare Workers AI",
        "env_var": "CLEF_API_KEY",
        "kind": "apikey",
        "description": "Cloudflare Workers AI (Clef e Clef-Flash Decision Models)",
        "docs_url": "https://developers.cloudflare.com/workers-ai/models/clef-flash/",
        "icon": "cloudflare",
        "env_var_aliases": ["CLOUDFLARE_API_KEY", "CLOUDFLARE_API_TOKEN"],
    },
    {
        "id": "ollama",
        "name": "Ollama Web Search",
        "env_var": "OLLAMA_API_KEY",
        "kind": "apikey",
        "description": "Chave para web search e serviços do Ollama.com",
        "docs_url": "https://ollama.com/settings/keys",
        "icon": "ollama",
    },
    {
        "id": "llamacpp",
        "name": "llama.cpp Server",
        "env_var": "LLAMACPP_API_KEY",
        "kind": "apikey",
        "description": "Chave de autenticação Bearer para instâncias protegidas do llama.cpp",
        "docs_url": "https://github.com/ggml-org/llama.cpp/tree/master/tools/server",
        "icon": "cpu",
    },
    {
        "id": "mailgun",
        "name": "Mailgun",
        "env_var": "MAILGUN_API_KEY",
        "kind": "apikey",
        "description": "Envio e recebimento de emails via Mailgun",
        "docs_url": "https://app.mailgun.com/settings/api-security",
        "icon": "mailgun",
    },
]

for _product in oauth_products():
    if not any(item["id"] == _product["id"] for item in INTEGRATIONS_REGISTRY):
        INTEGRATIONS_REGISTRY.append(_product)

for _integration in INTEGRATIONS_REGISTRY:
    if _integration["id"] in _OAUTH_TOKEN_VARIABLES:
        _integration["kind"] = "hybrid"

# Índice rápido por id
_REGISTRY_BY_ID: dict[str, Integration] = {i["id"]: i for i in INTEGRATIONS_REGISTRY}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _get_user(request: Request) -> User:
    """Executa a operação get user."""
    user = getattr(request.state, "user", None)
    if user is None:
        raise HTTPException(status_code=401, detail="Não autenticado")
    return user


def _oauth_configured(provider_id: str) -> bool:
    """True quando o operador desta instância registrou o app próprio no
    provider (GitHub App pro GitHub, OAuth App clássico pros demais — ver
    docstring do módulo) e setou CLIENT_ID + CLIENT_SECRET — sem isso, o
    fluxo `/auth/{provider}` sempre falha com 503 (ver
    `_github_cfg`/`_gitlab_cfg`/etc.). A UI usa isto pra só oferecer
    "Conectar via OAuth" quando o botão de fato funciona, caindo pro token
    manual (sempre disponível) caso contrário."""
    prefix = provider_id.upper().replace("-", "_")
    return bool(
        os.environ.get(f"{prefix}_OAUTH_CLIENT_ID")
        and os.environ.get(f"{prefix}_OAUTH_CLIENT_SECRET")
    )


def _github_cfg() -> tuple[str, str, str]:
    """Lê configuração do GitHub App nas env vars (client_id/secret do App
    registrado em https://github.com/settings/apps, não de um OAuth App
    clássico — ver docstring do módulo).

    Retorna (client_id, client_secret, redirect_uri).
    Levanta HTTPException 503 se não configurado.
    """
    client_id = os.environ.get("GITHUB_OAUTH_CLIENT_ID", "")
    client_secret = os.environ.get("GITHUB_OAUTH_CLIENT_SECRET", "")
    redirect_uri = (
        os.environ.get("GITHUB_OAUTH_REDIRECT_URI")
        or _gateway_callback_url("github")
        or "http://localhost:8080/auth/github/callback"
    )
    if not client_id or not client_secret:
        raise HTTPException(
            status_code=503,
            detail=(
                "GitHub App não configurado. "
                "Defina GITHUB_OAUTH_CLIENT_ID e GITHUB_OAUTH_CLIENT_SECRET."
            ),
        )
    return client_id, client_secret, redirect_uri


# ---------------------------------------------------------------------------
# Endpoints de integrações (listagem + status + verificação)
# ---------------------------------------------------------------------------


@router.get("/integrations")
async def list_integrations(request: Request) -> JsonObject:
    """Lista todas as integrações com status de conexão do usuário atual."""
    user = _get_user(request)
    try:
        from backend.rbac import auth as auth_svc

        overrides = await auth_svc.get_env_overrides(user.id)
    except Exception:
        overrides = {}

    from backend.rbac.auth import is_oauth_sourced

    broker_providers = await _broker_providers()
    items = []
    for integ in INTEGRATIONS_REGISTRY:
        env_vars = [integ["env_var"], *integ.get("env_var_aliases", [])]
        # Considera conectado se há override do usuário OU env global setada,
        # em qualquer um dos nomes aceitos (env_var principal ou alias).
        connected = any(overrides.get(v) or os.environ.get(v) for v in env_vars)
        # Diferente de `connected`: só true se o valor setado veio do fluxo
        # OAuth (callback em oauth.py), não de um token colado manualmente
        # num provider `hybrid` como GitHub — a UI usa isto pra decidir se
        # mostra as ações OAuth (desconectar via /auth/<provider>) em vez do
        # badge/remoção manual genéricos.
        oauth_provider_id = integ.get("parent", integ["id"])
        oauth_var = (
            _oauth_token_variable(oauth_provider_id)
            if oauth_provider_id in _BROKER_PROVIDERS
            else integ["env_var"]
        )
        oauth_connected = bool(
            overrides.get(oauth_var) and is_oauth_sourced(overrides, oauth_var)
        )
        connected = connected or bool(overrides.get(oauth_var))
        items.append(
            {
                **integ,
                "connected": connected,
                "oauth_connected": oauth_connected,
                # Nunca expõe o valor — apenas informa se existe
                # Anunciar o OAuth como disponível exige validação de produção
                # registrada em backend/services/integration_validation.py.
                "oauth_validated": (
                    is_oauth_validated(oauth_provider_id)
                    if integ["kind"] in ("oauth", "hybrid")
                    else False
                ),
                "oauth_configured": (
                    oauth_provider_id in broker_providers
                    or (
                        _oauth_configured(oauth_provider_id)
                        and _local_oauth_fallback_enabled()
                    )
                    if integ["kind"] in ("oauth", "hybrid")
                    else False
                ),
            }
        )
    return {"integrations": items}


@router.post("/integrations/{integration_id}/verify")
async def verify_integration(request: Request, integration_id: str) -> JsonObject:
    """Testa se a chave/token da integração está funcional."""
    _get_user(request)
    integ = _REGISTRY_BY_ID.get(integration_id)
    if integ is None:
        raise HTTPException(
            status_code=404, detail=f"Integração '{integration_id}' desconhecida"
        )

    # Lê do env efetivo (system + user overrides já mesclados pelo middleware),
    # tentando o env_var principal e, se ausente, os aliases aceitos. Não é
    # senha hardcoded (B105 falso-positivo) — é o valor inicial antes do loop.
    token = ""  # nosec B105
    for v in [integ["env_var"], *integ.get("env_var_aliases", [])]:
        token = os.environ.get(v, "")
        if token:
            break
    if not token:
        return {"ok": False, "message": "Chave não configurada"}

    try:
        ok, message = await _verify_apikey(integration_id, token)
        return {"ok": ok, "message": message}
    except Exception as exc:
        logger.warning(
            "verify_integration(%s) falhou (%s)", integration_id, type(exc).__name__
        )
        return {
            "ok": False,
            "message": f"Não foi possível verificar a chave ({type(exc).__name__})",
        }


async def _verify_apikey(integration_id: str, token: str) -> tuple[bool, str]:  # noqa: PLR0911
    """Faz uma chamada mínima para validar a chave de cada provedor."""
    import httpx

    async with httpx.AsyncClient(timeout=8) as client:
        if integration_id == "openai":
            r = await client.get(
                "https://api.openai.com/v1/models",
                headers={"Authorization": f"Bearer {token}"},
            )
            if r.status_code == 200:
                return True, "Chave válida"
            return False, f"OpenAI retornou {r.status_code}"

        if integration_id == "anthropic":
            r = await client.get(
                "https://api.anthropic.com/v1/models",
                headers={"x-api-key": token, "anthropic-version": "2023-06-01"},
            )
            if r.status_code == 200:
                return True, "Chave válida"
            return False, f"Anthropic retornou {r.status_code}"

        if integration_id == "cohere":
            # GET /v2/models lista modelos disponíveis — endpoint estável e
            # leve, sem custo; o antigo /v1/tokenize exigia um modelo válido
            # no body e retornava erro mesmo com chave correta se o modelo
            # tivesse sido descontinuado.
            r = await client.get(
                "https://api.cohere.com/v2/models",
                headers={"Authorization": f"Bearer {token}"},
            )
            if r.status_code == 200:
                return True, "Chave válida"
            try:
                err = r.json().get("message", "")
            except Exception:
                err = ""
            return False, err or f"Cohere retornou {r.status_code}"

        if integration_id == "tavily":
            r = await client.post(
                "https://api.tavily.com/search",
                json={"api_key": token, "query": "test", "max_results": 1},
            )
            if r.status_code in {200, 422}:
                return True, "Chave válida"
            return False, f"Tavily retornou {r.status_code}"

        if integration_id == "github":
            r = await client.get(
                "https://api.github.com/user",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/vnd.github+json",
                },
            )
            if r.status_code == 200:
                username = r.json().get("login", "")
                return True, f"Conectado como @{username}"
            return False, f"GitHub retornou {r.status_code}"

        if integration_id == "gitlab":
            base = os.environ.get("GITLAB_BASE_URL", "https://gitlab.com")
            r = await client.get(
                f"{base}/api/v4/user",
                headers={"Authorization": f"Bearer {token}"},
            )
            if r.status_code == 200:
                username = r.json().get("username", "")
                return True, f"Conectado como @{username}"
            return False, f"GitLab retornou {r.status_code}"

        if integration_id == "google":
            r = await client.get(
                "https://www.googleapis.com/oauth2/v3/userinfo",
                headers={"Authorization": f"Bearer {token}"},
            )
            if r.status_code == 200:
                email = r.json().get("email", "")
                return True, f"Conectado como {email}"
            return False, f"Google retornou {r.status_code}"

        if integration_id == "gemini":
            # Gemini usa a Google AI Studio API key — validada listando modelos.
            r = await client.get(
                "https://generativelanguage.googleapis.com/v1beta/models",
                params={"key": token},
            )
            if r.status_code == 200:
                return True, "Chave válida"
            try:
                err = r.json().get("error", {}).get("message", "")
            except Exception:
                err = ""
            return False, err or f"Gemini retornou {r.status_code}"

        if integration_id in ("google-drive", "gmail"):
            r = await client.get(
                "https://www.googleapis.com/oauth2/v3/userinfo",
                headers={"Authorization": f"Bearer {token}"},
            )
            if r.status_code == 200:
                return True, "Token Google válido"
            return False, f"Google retornou {r.status_code}"

        if integration_id == "slack":
            r = await client.get(
                "https://slack.com/api/auth.test",
                headers={"Authorization": f"Bearer {token}"},
            )
            data = r.json()
            if data.get("ok"):
                return True, f"Conectado como @{data.get('user', '')}"
            return False, data.get("error", "Token Slack inválido")

        if integration_id == "linear":
            r = await client.post(
                "https://api.linear.app/graphql",
                json={"query": "{ viewer { id name } }"},
                headers={"Authorization": token, "Content-Type": "application/json"},
            )
            if r.status_code == 200 and "data" in r.json():
                name = r.json()["data"]["viewer"]["name"]
                return True, f"Conectado como {name}"
            return False, f"Linear retornou {r.status_code}"

        if integration_id == "asana":
            r = await client.get(
                "https://app.asana.com/api/1.0/projects",
                params={"limit": 1},
                headers={"Authorization": f"Bearer {token}"},
            )
            if r.status_code == 200:
                return True, "Conexão Asana válida"
            return False, f"Asana retornou {r.status_code}"

        if integration_id == "notion":
            r = await client.get(
                "https://api.notion.com/v1/users/me",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Notion-Version": "2022-06-28",
                },
            )
            if r.status_code == 200:
                name = r.json().get("name", "")
                return True, f"Conectado como {name}"
            return False, f"Notion retornou {r.status_code}"

        if integration_id == "openrouter":
            r = await client.get(
                "https://openrouter.ai/api/v1/auth/key",
                headers={"Authorization": f"Bearer {token}"},
            )
            if r.status_code == 200:
                return True, "Chave OpenRouter válida"
            return False, f"OpenRouter retornou {r.status_code}"

        if integration_id == "cloudflare":
            # Testa a chave via endpoint de verificação de token ou listagem mínima do Workers AI
            r = await client.get(
                "https://api.cloudflare.com/client/v4/user/tokens/verify",
                headers={"Authorization": f"Bearer {token}"},
            )
            if r.status_code == 200:
                return True, "Token Cloudflare válido"
            return False, f"Cloudflare retornou {r.status_code}"

        if integration_id == "ollama":
            # Validação via header Bearer em endpoint autenticado do ollama.com
            r = await client.get(
                "https://ollama.com/api/me",
                headers={"Authorization": f"Bearer {token}"},
            )
            if r.status_code == 200:
                return True, "Chave Ollama válida"
            if r.status_code in {401, 403}:
                return False, f"Ollama rejeitou a chave ({r.status_code})"
            return True, "Chave salva (verificação não disponível para este provedor)"

        if integration_id == "llamacpp":
            # Validação no servidor local configurado ou loopback padrão via endpoint protegido
            base = os.environ.get("LLAMACPP_BASE_URL", "http://127.0.0.1:8080").rstrip(
                "/"
            )
            if base.endswith("/v1"):
                base = base[:-3].rstrip("/")
            try:
                r = await client.get(
                    f"{base}/props",
                    headers={"Authorization": f"Bearer {token}"},
                )
                if r.status_code in {401, 403}:
                    return False, "llama.cpp rejeitou a chave"
                if r.status_code == 200:
                    return True, "Servidor llama.cpp acessível com a chave"
                return False, f"llama.cpp retornou {r.status_code}"
            except Exception:
                return True, "Chave salva (servidor llama.cpp offline no momento)"

    # Provedores sem verificação automática
    return True, "Chave salva (verificação não disponível para este provedor)"


# ---------------------------------------------------------------------------
# GitHub OAuth
# ---------------------------------------------------------------------------


@router.get("/auth/github")
async def github_oauth_start(request: Request) -> RedirectResponse:
    """Inicia o fluxo OAuth do GitHub — redireciona para github.com/login/oauth."""
    broker_redirect = await _try_broker_start(request, "github")
    if broker_redirect is not None:
        return broker_redirect
    user = _get_user(request)
    client_id, _secret, redirect_uri = _github_cfg()

    scopes = ",".join(
        _REGISTRY_BY_ID["github"].get("oauth_scopes", ["repo", "user:email"])
    )
    # O state é aleatório e de uso único; só o usuário que iniciou a transação
    # consegue finalizá-la (ver backend/services/oauth_state.py).
    state, challenge = oauth_state.begin(user.id, "github")
    url = "https://github.com/login/oauth/authorize?" + urllib.parse.urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "scope": scopes,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    return RedirectResponse(url=url, status_code=302)


@router.get("/auth/github/callback")
async def github_oauth_callback(
    request: Request, code: str = "", state: str = ""
) -> RedirectResponse:
    """Callback do GitHub — troca code por token e salva como env_override."""
    if not code:
        raise HTTPException(status_code=400, detail="Parâmetro 'code' ausente")

    client_id, client_secret, redirect_uri = _github_cfg()
    try:
        transaction = oauth_state.consume(state, "github")
    except oauth_state.OAuthStateError:
        return RedirectResponse(
            url="/?oauth_error=github_invalid_state", status_code=302
        )

    # Troca o code pelo access_token
    import httpx

    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(
            "https://github.com/login/oauth/access_token",
            json={
                "client_id": client_id,
                "client_secret": client_secret,
                "code": code,
                "redirect_uri": redirect_uri,
                "code_verifier": transaction.code_verifier,
            },
            headers={"Accept": "application/json"},
        )

    if r.status_code != 200:
        logger.error("GitHub token exchange failed: %s", r.text)
        return RedirectResponse(
            url="/?oauth_error=github_exchange_failed", status_code=302
        )

    data = r.json()
    access_token = data.get("access_token", "")
    if not access_token:
        logger.error("GitHub callback: token ausente na resposta: %s", data)
        return RedirectResponse(url="/?oauth_error=github_no_token", status_code=302)

    # Salva como env_override do usuário identificado pelo state
    user_id = transaction.user_id
    try:
        from backend.rbac import auth as auth_svc

        await auth_svc.set_env_override(
            user_id, "GITHUB_TOKEN", access_token, source="oauth"
        )
        logger.info("GitHub OAuth: token salvo para user_id=%s", user_id)
    except Exception as exc:
        logger.exception("GitHub OAuth: falha ao salvar token: %s", exc)
        return RedirectResponse(url="/?oauth_error=github_save_failed", status_code=302)

    return RedirectResponse(url="/?oauth_success=github", status_code=302)


@router.get("/auth/github/status")
async def github_oauth_status(request: Request) -> JsonObject:
    """Retorna se o GitHub está conectado e o username associado."""
    user = _get_user(request)
    try:
        from backend.rbac import auth as auth_svc

        overrides = await auth_svc.get_env_overrides(user.id)
        token = overrides.get("GITHUB_TOKEN") or os.environ.get("GITHUB_TOKEN", "")
    except Exception:
        token = os.environ.get("GITHUB_TOKEN", "")

    if not token:
        return {"connected": False, "username": None}

    # Resolve username via API do GitHub
    try:
        import httpx

        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(
                "https://api.github.com/user",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/vnd.github+json",
                },
            )
        if r.status_code == 200:
            return {"connected": True, "username": r.json().get("login")}
    except Exception:
        pass

    return {"connected": True, "username": None}


@router.delete("/auth/github")
async def github_oauth_disconnect(request: Request) -> JsonObject:
    """Remove o GITHUB_TOKEN dos env_overrides do usuário."""
    user = _get_user(request)
    try:
        from backend.rbac import auth as auth_svc

        await auth_svc.delete_env_override(user.id, "GITHUB_TOKEN")
        logger.info("GitHub OAuth: token removido para user_id=%s", user.id)
    except Exception as exc:
        logger.warning("GitHub OAuth disconnect error: %s", exc)
    return {"status": "disconnected"}


# ---------------------------------------------------------------------------
# GitLab OAuth
# ---------------------------------------------------------------------------


def _gitlab_cfg() -> tuple[str, str, str, str]:
    """Executa a operação gitlab cfg."""
    client_id = os.environ.get("GITLAB_OAUTH_CLIENT_ID", "")
    client_secret = os.environ.get("GITLAB_OAUTH_CLIENT_SECRET", "")
    base_url = os.environ.get("GITLAB_BASE_URL", "https://gitlab.com")
    redirect_uri = (
        os.environ.get("GITLAB_OAUTH_REDIRECT_URI")
        or _gateway_callback_url("gitlab")
        or "http://localhost:8080/auth/gitlab/callback"
    )
    if not client_id or not client_secret:
        raise HTTPException(
            status_code=503,
            detail="GitLab OAuth não configurado. Defina GITLAB_OAUTH_CLIENT_ID e GITLAB_OAUTH_CLIENT_SECRET.",
        )
    return client_id, client_secret, base_url, redirect_uri


@router.get("/auth/gitlab")
async def gitlab_oauth_start(request: Request) -> RedirectResponse:
    """Executa a operação gitlab oauth start."""
    broker_redirect = await _try_broker_start(request, "gitlab")
    if broker_redirect is not None:
        return broker_redirect
    user = _get_user(request)
    client_id, _secret, base_url, redirect_uri = _gitlab_cfg()
    scopes = " ".join(
        _REGISTRY_BY_ID["gitlab"].get("oauth_scopes", ["api", "read_user"])
    )
    state, challenge = oauth_state.begin(user.id, "gitlab")
    url = f"{base_url}/oauth/authorize?" + urllib.parse.urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": scopes,
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    return RedirectResponse(url=url, status_code=302)


@router.get("/auth/gitlab/callback")
async def gitlab_oauth_callback(
    request: Request, code: str = "", state: str = ""
) -> RedirectResponse:
    """Executa a operação gitlab oauth callback."""
    if not code:
        raise HTTPException(status_code=400, detail="Parâmetro 'code' ausente")
    client_id, client_secret, base_url, redirect_uri = _gitlab_cfg()
    try:
        transaction = oauth_state.consume(state, "gitlab")
    except oauth_state.OAuthStateError:
        return RedirectResponse(
            url="/?oauth_error=gitlab_invalid_state", status_code=302
        )

    import httpx

    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(
            f"{base_url}/oauth/token",
            json={
                "client_id": client_id,
                "client_secret": client_secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
                "code_verifier": transaction.code_verifier,
            },
        )

    if r.status_code != 200:
        logger.error("GitLab token exchange failed: %s", r.text)
        return RedirectResponse(
            url="/?oauth_error=gitlab_exchange_failed", status_code=302
        )

    access_token = r.json().get("access_token", "")
    if not access_token:
        return RedirectResponse(url="/?oauth_error=gitlab_no_token", status_code=302)

    try:
        from backend.rbac import auth as auth_svc

        await auth_svc.set_env_override(
            transaction.user_id, "GITLAB_TOKEN", access_token, source="oauth"
        )
        logger.info("GitLab OAuth: token salvo para user_id=%s", transaction.user_id)
    except Exception as exc:
        logger.exception("GitLab OAuth: falha ao salvar token: %s", exc)
        return RedirectResponse(url="/?oauth_error=gitlab_save_failed", status_code=302)

    return RedirectResponse(url="/?oauth_success=gitlab", status_code=302)


@router.get("/auth/gitlab/status")
async def gitlab_oauth_status(request: Request) -> JsonObject:
    """Executa a operação gitlab oauth status."""
    user = _get_user(request)
    try:
        from backend.rbac import auth as auth_svc

        overrides = await auth_svc.get_env_overrides(user.id)
        token = overrides.get("GITLAB_TOKEN") or os.environ.get("GITLAB_TOKEN", "")
    except Exception:
        token = os.environ.get("GITLAB_TOKEN", "")

    if not token:
        return {"connected": False, "username": None}

    try:
        import httpx

        base_url = os.environ.get("GITLAB_BASE_URL", "https://gitlab.com")
        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(
                f"{base_url}/api/v4/user",
                headers={"Authorization": f"Bearer {token}"},
            )
        if r.status_code == 200:
            return {"connected": True, "username": r.json().get("username")}
    except Exception:
        pass

    return {"connected": True, "username": None}


@router.delete("/auth/gitlab")
async def gitlab_oauth_disconnect(request: Request) -> JsonObject:
    """Executa a operação gitlab oauth disconnect."""
    user = _get_user(request)
    try:
        from backend.rbac import auth as auth_svc

        await auth_svc.delete_env_override(user.id, "GITLAB_TOKEN")
    except Exception as exc:
        logger.warning("GitLab disconnect error: %s", exc)
    return {"status": "disconnected"}


# ---------------------------------------------------------------------------
# Google OAuth (Drive + Gmail)
# ---------------------------------------------------------------------------


def _google_cfg() -> tuple[str, str, str]:
    """Executa a operação google cfg."""
    client_id = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "")
    client_secret = os.environ.get("GOOGLE_OAUTH_CLIENT_SECRET", "")
    redirect_uri = (
        os.environ.get("GOOGLE_OAUTH_REDIRECT_URI")
        or _gateway_callback_url("google")
        or "http://localhost:8080/auth/google/callback"
    )
    if not client_id or not client_secret:
        raise HTTPException(
            status_code=503,
            detail="Google OAuth não configurado. Defina GOOGLE_OAUTH_CLIENT_ID e GOOGLE_OAUTH_CLIENT_SECRET.",
        )
    return client_id, client_secret, redirect_uri


@router.get("/auth/google")
async def google_oauth_start(request: Request) -> RedirectResponse:
    """Executa a operação google oauth start."""
    broker_redirect = await _try_broker_start(request, "google")
    if broker_redirect is not None:
        return broker_redirect
    user = _get_user(request)
    client_id, _secret, redirect_uri = _google_cfg()
    scopes = (
        "openid email profile "
        "https://www.googleapis.com/auth/drive.readonly "
        "https://www.googleapis.com/auth/gmail.readonly"
    )
    state, challenge = oauth_state.begin(user.id, "google")
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(
        {
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": scopes,
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
    )
    return RedirectResponse(url=url, status_code=302)


@router.get("/auth/google/callback")
async def google_oauth_callback(
    request: Request, code: str = "", state: str = ""
) -> RedirectResponse:
    """Executa a operação google oauth callback."""
    if not code:
        raise HTTPException(status_code=400, detail="Parâmetro 'code' ausente")
    client_id, client_secret, redirect_uri = _google_cfg()
    try:
        transaction = oauth_state.consume(state, "google")
    except oauth_state.OAuthStateError:
        return RedirectResponse(
            url="/?oauth_error=google_invalid_state", status_code=302
        )

    import httpx

    async with httpx.AsyncClient(timeout=10) as client:
        r = await client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
                "code_verifier": transaction.code_verifier,
            },
        )

    if r.status_code != 200:
        logger.error("Google token exchange failed: %s", r.text)
        return RedirectResponse(
            url="/?oauth_error=google_exchange_failed", status_code=302
        )

    data = r.json()
    access_token = data.get("access_token", "")
    refresh_token = data.get("refresh_token", "")
    if not access_token:
        return RedirectResponse(url="/?oauth_error=google_no_token", status_code=302)

    try:
        from backend.rbac import auth as auth_svc

        await auth_svc.set_env_override(
            transaction.user_id, "GOOGLE_ACCESS_TOKEN", access_token, source="oauth"
        )
        if refresh_token:
            await auth_svc.set_env_override(
                transaction.user_id,
                "GOOGLE_REFRESH_TOKEN",
                refresh_token,
                source="oauth",
            )
        logger.info("Google OAuth: token salvo para user_id=%s", transaction.user_id)
    except Exception as exc:
        logger.exception("Google OAuth: falha ao salvar token: %s", exc)
        return RedirectResponse(url="/?oauth_error=google_save_failed", status_code=302)

    return RedirectResponse(url="/?oauth_success=google", status_code=302)


@router.get("/auth/google/status")
async def google_oauth_status(request: Request) -> JsonObject:
    """Executa a operação google oauth status."""
    user = _get_user(request)
    try:
        from backend.rbac import auth as auth_svc

        overrides = await auth_svc.get_env_overrides(user.id)
        token = overrides.get("GOOGLE_ACCESS_TOKEN") or os.environ.get(
            "GOOGLE_ACCESS_TOKEN", ""
        )
    except Exception:
        token = os.environ.get("GOOGLE_ACCESS_TOKEN", "")

    if not token:
        return {"connected": False, "email": None}

    try:
        import httpx

        async with httpx.AsyncClient(timeout=5) as client:
            r = await client.get(
                "https://www.googleapis.com/oauth2/v3/userinfo",
                headers={"Authorization": f"Bearer {token}"},
            )
        if r.status_code == 200:
            info = r.json()
            return {
                "connected": True,
                "email": info.get("email"),
                "name": info.get("name"),
            }
    except Exception:
        pass

    return {"connected": True, "email": None}


@router.delete("/auth/google")
async def google_oauth_disconnect(request: Request) -> JsonObject:
    """Executa a operação google oauth disconnect."""
    user = _get_user(request)
    try:
        from backend.rbac import auth as auth_svc

        await auth_svc.delete_env_override(user.id, "GOOGLE_ACCESS_TOKEN")
        await auth_svc.delete_env_override(user.id, "GOOGLE_REFRESH_TOKEN")
        await auth_svc.delete_env_override(user.id, "GOOGLE_TOKEN_EXPIRES_AT")
    except Exception as exc:
        logger.warning("Google disconnect error: %s", exc)
    return {"status": "disconnected"}


@router.delete("/auth/{provider}")
async def disconnect_integration_oauth(provider: str, request: Request) -> JsonObject:
    """Remove apenas as credenciais OAuth da integração do usuário."""
    user = _get_user(request)
    if provider not in _BROKER_PROVIDERS:
        raise HTTPException(status_code=404, detail="Integração OAuth desconhecida")
    from backend.rbac import auth as auth_svc

    token_var = _oauth_token_variable(provider)
    prefix = token_var.removesuffix("_TOKEN")
    for key in (token_var, prefix + "_REFRESH_TOKEN", prefix + "_EXPIRES_AT"):
        await auth_svc.delete_env_override(user.id, key)
    return {"status": "disconnected"}
