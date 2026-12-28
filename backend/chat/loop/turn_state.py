"""Contrato explícito do ciclo de vida de um turno do agente.

O backend é a autoridade desse estado. O frontend deve projetar os eventos
persistidos, nunca inferir conclusão por texto, timeout ou ausência de chunks.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from time import time
from typing import Final

from backend.core.types.contracts import JsonObject


class TurnStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    REASONING = "reasoning"
    TOOL_ACTIVITY = "tool_activity"
    AWAITING_MODEL = "awaiting_model"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


TERMINAL_STATUSES: Final[frozenset[TurnStatus]] = frozenset(
    {TurnStatus.COMPLETED, TurnStatus.FAILED, TurnStatus.CANCELLED, TurnStatus.UNKNOWN}
)

_TRANSITIONS: Final[dict[TurnStatus, frozenset[TurnStatus]]] = {
    TurnStatus.QUEUED: frozenset(
        {TurnStatus.RUNNING, TurnStatus.CANCELLED, TurnStatus.UNKNOWN}
    ),
    TurnStatus.RUNNING: frozenset(
        {
            TurnStatus.REASONING,
            TurnStatus.TOOL_ACTIVITY,
            TurnStatus.AWAITING_MODEL,
            TurnStatus.COMPLETED,
            TurnStatus.FAILED,
            TurnStatus.CANCELLED,
            TurnStatus.UNKNOWN,
        }
    ),
    TurnStatus.REASONING: frozenset(
        {
            TurnStatus.REASONING,
            TurnStatus.TOOL_ACTIVITY,
            TurnStatus.AWAITING_MODEL,
            TurnStatus.COMPLETED,
            TurnStatus.FAILED,
            TurnStatus.CANCELLED,
            TurnStatus.UNKNOWN,
        }
    ),
    TurnStatus.TOOL_ACTIVITY: frozenset(
        {
            TurnStatus.TOOL_ACTIVITY,
            TurnStatus.REASONING,
            TurnStatus.AWAITING_MODEL,
            TurnStatus.COMPLETED,
            TurnStatus.FAILED,
            TurnStatus.CANCELLED,
            TurnStatus.UNKNOWN,
        }
    ),
    TurnStatus.AWAITING_MODEL: frozenset(
        {
            TurnStatus.RUNNING,
            TurnStatus.REASONING,
            TurnStatus.TOOL_ACTIVITY,
            TurnStatus.COMPLETED,
            TurnStatus.FAILED,
            TurnStatus.CANCELLED,
            TurnStatus.UNKNOWN,
        }
    ),
    TurnStatus.COMPLETED: frozenset(),
    TurnStatus.FAILED: frozenset(),
    TurnStatus.CANCELLED: frozenset(),
    TurnStatus.UNKNOWN: frozenset(),
}


@dataclass(slots=True)
class TurnState:
    """Estado mínimo persistível e monotônico de um turno."""

    turn_id: str
    run_id: str
    status: TurnStatus = TurnStatus.QUEUED
    sequence: int = 0
    owner_generation: int = 0
    updated_at: float = field(default_factory=time)

    @property
    def terminal(self) -> bool:
        return self.status in TERMINAL_STATUSES

    def transition(self, status: TurnStatus, *, sequence: int | None = None) -> None:
        """Aplica uma transição válida, recusando regressões e replay antigo."""
        if self.terminal:
            raise ValueError(f"turno terminal não aceita transição: {self.status}")
        if status not in _TRANSITIONS[self.status]:
            raise ValueError(f"transição inválida: {self.status} -> {status}")
        if sequence is not None and sequence <= self.sequence:
            raise ValueError("sequência do evento deve ser estritamente crescente")
        self.status = status
        self.sequence = self.sequence + 1 if sequence is None else sequence
        self.updated_at = time()

    def event(self, *, phase: str = "state") -> JsonObject:
        """Serializa o estado sem incluir prompt, argumentos ou conteúdo sensível."""
        return {
            "kind": "turn_state",
            "phase": phase,
            "turn_id": self.turn_id,
            "run_id": self.run_id,
            "status": self.status.value,
            "sequence": self.sequence,
            "owner_generation": self.owner_generation,
        }
