"""Nenhum teste pode abrir a janela do desktop na máquina de quem o roda."""

from __future__ import annotations

from pathlib import Path

import pytest

_TESTS = Path(__file__).parents[1]
_SPAWNERS = sorted(
    path
    for path in _TESTS.rglob("*.py")
    if path != Path(__file__) and '"backend.main",' in path.read_text(encoding="utf-8")
)


def test_spawners_are_found() -> None:
    assert _SPAWNERS


@pytest.mark.parametrize("path", _SPAWNERS, ids=lambda path: path.name)
def test_spawned_backend_runs_headless(path: Path) -> None:
    source = path.read_text(encoding="utf-8")

    assert "VECTORA_HEADLESS" in source or '"--headless"' in source


def test_real_electron_suite_is_skipped_when_headless() -> None:
    suite = _TESTS / "unit" / "test_electron_sidecar_real.py"

    assert "VECTORA_HEADLESS" in suite.read_text(encoding="utf-8")
