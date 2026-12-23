"""Manifesto de orçamento e checkpoint operacional do contexto enviado."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field

ContextDomain = Literal[
    "system",
    "short_term",
    "session",
    "project",
    "vector_rag",
    "structural_graph",
]


from backend.core.types.contracts import JsonObject


class ContextCheckpointContract(BaseModel):
    """Contrato serializável comum para checkpoints persistidos."""

    model_config = ConfigDict(extra="allow")

    checkpoint_id: str
    last_sequence: int = 0
    source_hash: str = ""
    schema_version: str = "context.v1"
    state: JsonObject = Field(default_factory=dict)
    artifact_refs: list[str] = Field(default_factory=list)
    created_at: str = ""


class ContextBlockDict(TypedDict):
    domain: ContextDomain
    title: str
    token_count: int
    reason: str
    provenance: str | None
    untrusted_content: bool


class ContextManifestEvidence(TypedDict):
    kind: Literal["context_manifest"]
    total_tokens: int
    untrusted_content: bool
    blocks_count: int
    blocks: list[ContextBlockDict]
    compacted: bool
    created_at: str


@dataclass
class ContextBlock:
    """Bloco individual carregado no contexto do modelo com proveniência explícita."""

    domain: ContextDomain
    title: str
    token_count: int
    reason: str
    provenance: str | None = None
    untrusted_content: bool = False

    def to_dict(self) -> ContextBlockDict:
        """Executa a operação to dict."""
        return {
            "domain": self.domain,
            "title": self.title,
            "token_count": self.token_count,
            "reason": self.reason,
            "provenance": self.provenance,
            "untrusted_content": self.untrusted_content,
        }


@dataclass
class ContextManifest:
    """Manifesto completo de contexto carregado para a invocação do modelo."""

    blocks: list[ContextBlock] = field(default_factory=list)
    total_tokens: int = 0
    untrusted_content: bool = False
    compacted: bool = False
    created_at: str = field(default_factory=lambda: datetime.now(UTC).isoformat())

    def to_evidence_entry(self) -> ContextManifestEvidence:
        """Executa a operação to evidence entry."""
        return {
            "kind": "context_manifest",
            "total_tokens": self.total_tokens,
            "untrusted_content": self.untrusted_content,
            "blocks_count": len(self.blocks),
            "blocks": [b.to_dict() for b in self.blocks],
            "compacted": self.compacted,
            "created_at": self.created_at,
        }
