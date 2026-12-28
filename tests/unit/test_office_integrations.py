"""Contratos das consultas OAuth do Google e Microsoft."""

import httpx
import pytest

from backend.auth.oauth import oauth_http
from backend.integrations.office.tools import office
from backend.tools.context import ToolContext


@pytest.mark.asyncio
async def test_google_document_requires_safe_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def unexpected(
        provider: str, url: str, params: dict[str, str], ctx: ToolContext | None
    ) -> str:
        pytest.fail("ID inválido não deve gerar requisição")

    monkeypatch.setattr(office, "oauth_json_get", unexpected)
    assert "ID válido" in await office.google_workspace_read("document", "../secret")
    assert "ID válido" in await office.microsoft_excel_read("../secret")


@pytest.mark.asyncio
async def test_office_uses_product_token_and_handles_denial(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def token(
        ctx: ToolContext | None, provider: str, variable: str, manual: str
    ) -> tuple[str, bool]:
        assert provider == "outlook-mail"
        assert variable == manual == "OUTLOOK_MAIL_ACCESS_TOKEN"
        return "test-token", True

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url == "https://graph.microsoft.com/v1.0/me/messages"
        assert request.headers["Authorization"] == "Bearer test-token"
        return httpx.Response(403)

    original = httpx.AsyncClient
    monkeypatch.setattr(oauth_http, "integration_token", token)
    monkeypatch.setattr(
        oauth_http.httpx,
        "AsyncClient",
        lambda **kwargs: original(transport=httpx.MockTransport(respond), **kwargs),
    )
    assert "HTTP 403" in await office.microsoft_graph_read("mail")


@pytest.mark.asyncio
async def test_google_document_uses_its_own_connection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, str]] = []

    async def read(
        provider: str, url: str, params: dict[str, str], ctx: ToolContext | None
    ) -> str:
        calls.append((provider, url))
        return "document"

    monkeypatch.setattr(office, "oauth_json_get", read)
    assert await office.google_workspace_read("document", "abc-123") == "document"
    assert calls == [
        ("google-docs", "https://docs.googleapis.com/v1/documents/abc-123")
    ]
