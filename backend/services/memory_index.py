"""Busca conjunta do conteúdo persistente disponível na Memory Workbench.

Memórias textuais e documentos RAG continuam usando seus próprios stores e
recuperadores. Este módulo apenas entrega os resultados dos dois caminhos no
mesmo contrato de apresentação, sem transformar metadados de buckets em
resultados de conhecimento.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Literal

from backend.tools.context import ToolContext
from backend.vtypes.contracts import (
    JsonObject,
    object_or_empty,
    objects_in,
    text_or_empty,
)

logger = logging.getLogger(__name__)

MemoryHitType = Literal["fact", "document"]
ALL_MEMORY_HIT_TYPES: frozenset[MemoryHitType] = frozenset({"fact", "document"})


@dataclass(slots=True)
class MemoryIndexHit:
    type: MemoryHitType
    id: str
    title: str
    snippet: str
    score: float | None = None


def _payload(raw: str, *, source: str) -> JsonObject:
    try:
        value = json.loads(raw)
    except (TypeError, ValueError):
        logger.warning("memory_index: resposta inválida do recuperador %s", source)
        return {}
    return object_or_empty(value)


async def _search_facts(
    query: str, *, user_id: str, org_id: str, workspace_id: str, limit: int
) -> list[MemoryIndexHit]:
    """Use o mesmo escopo e recuperador semântico da ferramenta de memória."""
    try:
        from backend.services.agent_factory import get_store
        from backend.tools.memory import search_memory

        context = ToolContext(user_id=user_id, org_id=org_id, workspace_id=workspace_id)
        context.store = await get_store()
        data = _payload(
            await search_memory(context, query=query, limit=limit), source="fact"
        )
        hits: list[MemoryIndexHit] = []
        for item in objects_in(data.get("memories", []))[:limit]:
            content = text_or_empty(item.get("content"))
            if not content:
                continue
            key = text_or_empty(item.get("key"))
            score = item.get("score")
            hits.append(
                MemoryIndexHit(
                    type="fact",
                    id=key,
                    title=key,
                    snippet=content,
                    score=(
                        float(score)
                        if isinstance(score, int | float)
                        and not isinstance(score, bool)
                        else None
                    ),
                )
            )
        return hits
    except Exception:
        logger.exception(
            "memory_index: busca de memórias falhou (workspace_id=%s)",
            workspace_id,
        )
        return []


async def _search_documents(
    query: str, *, user_id: str, org_id: str, workspace_id: str, limit: int
) -> list[MemoryIndexHit]:
    """Use a busca RAG do agente, incluindo chunks e reranking configurado."""
    if not workspace_id:
        return []
    try:
        from backend.services.agent_factory import get_store
        from backend.tools.rag import vector_search

        context = ToolContext(user_id=user_id, org_id=org_id, workspace_id=workspace_id)
        context.store = await get_store()
        data = _payload(
            await vector_search(context, query=query, limit=limit), source="document"
        )
        hits: list[MemoryIndexHit] = []
        for index, item in enumerate(objects_in(data.get("results", []))[:limit]):
            content = text_or_empty(item.get("content"))
            if not content:
                continue
            metadata = object_or_empty(item.get("metadata", {}))
            collection = text_or_empty(item.get("collection")) or "rag"
            score = item.get("score")
            hits.append(
                MemoryIndexHit(
                    type="document",
                    id=text_or_empty(item.get("id")) or f"{collection}:{index}",
                    title=text_or_empty(metadata.get("source")) or collection,
                    snippet=content,
                    score=(
                        float(score)
                        if isinstance(score, int | float)
                        and not isinstance(score, bool)
                        else None
                    ),
                )
            )
        return hits
    except Exception:
        logger.exception(
            "memory_index: busca RAG falhou (workspace_id=%s)", workspace_id
        )
        return []


async def search_unified_memory(
    query: str,
    user_id: str,
    org_id: str = "",
    workspace_id: str | None = None,
    types: frozenset[MemoryHitType] | None = None,
    limit: int = 20,
) -> list[MemoryIndexHit]:
    """Busca fatos e chunks RAG na mesma solicitação, com peso igual por tipo.

    Os stores são diferentes e seus scores não são comparáveis. Por isso,
    preservamos a ordem de relevância fornecida por cada recuperador e
    intercalamos os resultados, impedindo que a escala de um backend esconda
    todo o outro tipo de conhecimento.
    """
    if not query.strip() or limit <= 0:
        return []
    wanted = types or ALL_MEMORY_HIT_TYPES
    facts: list[MemoryIndexHit] = []
    documents: list[MemoryIndexHit] = []
    if "fact" in wanted:
        facts = await _search_facts(
            query,
            user_id=user_id,
            org_id=org_id,
            workspace_id=workspace_id or "",
            limit=limit,
        )
    if "document" in wanted:
        documents = await _search_documents(
            query,
            user_id=user_id,
            org_id=org_id,
            workspace_id=workspace_id or "",
            limit=limit,
        )

    combined: list[MemoryIndexHit] = []
    for index in range(max(len(facts), len(documents))):
        if index < len(facts):
            combined.append(facts[index])
        if index < len(documents):
            combined.append(documents[index])
        if len(combined) >= limit:
            break
    return combined[:limit]
