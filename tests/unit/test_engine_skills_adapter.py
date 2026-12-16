"""Contract tests for the Vectora boundary to Engine skill validation."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.workspace.skills_lock import validate_installed_dependencies


def test_engine_validates_installed_skills(monkeypatch: pytest.MonkeyPatch) -> None:
    validate = Mock(return_value=["base", "app"])
    monkeypatch.setitem(
        __import__("sys").modules,
        "vectora_engine",
        SimpleNamespace(validate_installed_skills=validate),
    )
    candidates = {"base": ("1.0.0", {}), "app": ("1.0.0", {"base": "^1.0.0"})}
    assert validate_installed_dependencies(candidates) == ["base", "app"]
    validate.assert_called_once_with(candidates)


def test_engine_errors_keep_product_error_contract(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    validate = Mock(side_effect=RuntimeError("missing dependency: base"))
    monkeypatch.setitem(
        __import__("sys").modules,
        "vectora_engine",
        SimpleNamespace(validate_installed_skills=validate),
    )
    with pytest.raises(ValueError, match="dependência ausente"):
        validate_installed_dependencies({"app": ("1.0.0", {"base": "^1.0.0"})})
