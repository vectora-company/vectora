"""A suíte do app instalado roda sem o código-fonte do repositório."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

_SUITE = Path(__file__).parents[1] / "installed_tests" / "test_installed_runtime.py"


def _import_alone(path: Path) -> subprocess.CompletedProcess[str]:
    code = (
        "import runpy, sys\n"
        "sys.modules['backend'] = None\n"
        "sys.modules['tests'] = None\n"
        "runpy.run_path(sys.argv[1])\n"
    )
    return subprocess.run(  # noqa: S603
        [sys.executable, "-c", code, str(path)],
        capture_output=True,
        check=False,
        text=True,
        timeout=60,
    )


def test_installed_suite_imports_without_repository_packages() -> None:
    result = _import_alone(_SUITE)

    assert result.returncode == 0, result.stderr


def test_repository_import_is_detected(tmp_path: Path) -> None:
    suite = tmp_path / "suite.py"
    suite.write_text("import backend\n", encoding="utf-8")

    assert _import_alone(suite).returncode != 0
