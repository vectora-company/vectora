"""Consulta de arquivos Figma pela conta conectada."""

from __future__ import annotations

import json
import re

import httpx

from backend.auth.oauth.oauth_credentials import integration_token
from backend.tools.context import ToolContext
from backend.tools.registry import ToolExtras, vtool


@vtool(extras=ToolExtras(destructive=False, category="integrations", icon="file"))
async def figma_read_file(
    file_key: str, depth: int = 2, ctx: ToolContext | None = None
) -> str:
    """Lê a estrutura de um arquivo Figma pela chave do arquivo.

    Args:
        file_key: Chave presente na URL do arquivo Figma.
        depth: Profundidade da estrutura, de 1 a 5.
    """
    if not re.fullmatch(r"[A-Za-z0-9]{1,128}", file_key):
        return "Chave de arquivo Figma inválida."
    token, _ = await integration_token(
        ctx, "figma", "FIGMA_ACCESS_TOKEN", "FIGMA_API_KEY"
    )
    if not token:
        return "Conecte sua conta Figma em Integrações."
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=False) as client:
            response = await client.get(
                f"https://api.figma.com/v1/files/{file_key}",
                params={"depth": max(1, min(depth, 5))},
                headers={"Authorization": f"Bearer {token}"},
            )
        if response.status_code != 200:
            return f"Figma retornou HTTP {response.status_code}."
        return json.dumps(response.json(), ensure_ascii=False)
    except (httpx.HTTPError, ValueError):
        return "Não foi possível consultar o Figma."
