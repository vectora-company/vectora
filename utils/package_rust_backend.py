"""Compila o host Rust e o inclui ao lado da ponte Python do instalador."""

from __future__ import annotations

import os
import shutil
import subprocess  # nosec B404
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    target = Path(os.environ.get("CARGO_TARGET_DIR", ROOT.parent / "engine" / "target"))
    if not target.is_absolute():
        target = ROOT / target
    cargo = shutil.which("cargo")
    if cargo is None:
        raise RuntimeError("Cargo não encontrado no PATH")
    subprocess.run(  # noqa: S603  # nosec B603
        [
            cargo,
            "build",
            "--release",
            "--locked",
            "--manifest-path",
            str(ROOT / "backend-rust" / "Cargo.toml"),
            "--target-dir",
            str(target),
        ],
        check=True,
        cwd=ROOT,
        env={**os.environ, "CARGO_BUILD_JOBS": os.environ.get("CARGO_BUILD_JOBS", "2")},
    )
    name = "vectora-backend.exe" if sys.platform == "win32" else "vectora-backend"
    destination = ROOT / "dist" / "vectora" / name
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(target / "release" / name, destination)


if __name__ == "__main__":
    main()
