from __future__ import annotations

import pytest

from backend.chat.loop.turn_state import TurnState, TurnStatus


def test_turn_state_follows_durable_tool_cycle() -> None:
    state = TurnState(turn_id="turn-1", run_id="run-1")
    state.transition(TurnStatus.RUNNING)
    state.transition(TurnStatus.REASONING)
    state.transition(TurnStatus.TOOL_ACTIVITY)
    state.transition(TurnStatus.AWAITING_MODEL)
    state.transition(TurnStatus.COMPLETED)

    assert state.terminal
    assert state.sequence == 5


def test_turn_state_rejects_regression_and_terminal_reuse() -> None:
    state = TurnState(turn_id="turn-1", run_id="run-1")
    state.transition(TurnStatus.RUNNING)

    with pytest.raises(ValueError, match="transição inválida"):
        state.transition(TurnStatus.QUEUED)

    state.transition(TurnStatus.COMPLETED)
    with pytest.raises(ValueError, match="terminal"):
        state.transition(TurnStatus.RUNNING)


def test_turn_state_rejects_replayed_sequence() -> None:
    state = TurnState(turn_id="turn-1", run_id="run-1")
    state.transition(TurnStatus.RUNNING, sequence=4)

    with pytest.raises(ValueError, match="estritamente crescente"):
        state.transition(TurnStatus.REASONING, sequence=4)


def test_turn_state_event_is_redacted_and_replayable() -> None:
    state = TurnState(turn_id="turn-1", run_id="run-1")
    state.transition(TurnStatus.RUNNING)

    event = state.event(phase="turn_started")

    assert event == {
        "kind": "turn_state",
        "phase": "turn_started",
        "turn_id": "turn-1",
        "run_id": "run-1",
        "status": "running",
        "sequence": 1,
        "owner_generation": 0,
    }
    assert "prompt" not in event
    assert "args" not in event
