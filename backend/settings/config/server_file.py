"""Atomic access to the shared, local TOML configuration."""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
import tomllib
from collections.abc import Generator
from pathlib import Path


@contextlib.contextmanager
def config_lock(path: Path) -> Generator[None]:
    """Serialize writers with the Rust host's config.toml.lock."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_name(path.name + ".lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            lock.seek(0)
            if not lock.read(1):
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if os.name == "nt":
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(lock, fcntl.LOCK_UN)


def read_server_config(path: Path) -> dict[str, str | int | bool]:
    try:
        with path.open("rb") as source:
            section = tomllib.load(source).get("server", {})
    except FileNotFoundError:
        return {}
    if not isinstance(section, dict):
        raise ValueError("Seção server inválida")
    result: dict[str, str | int | bool] = {}
    for key in ("default_model", "max_recursion", "allow_public_signup"):
        if key in section:
            value = section[key]
            if not isinstance(value, (str, int, bool)):
                raise ValueError(f"Campo inválido em server: {key}")
            result[key] = value
    return result


def update_section(
    path: Path, section: str, values: dict[str, str | int | bool | None]
) -> None:
    """Update scalar keys without disturbing unrelated sections."""
    with config_lock(path):
        source = path.read_text(encoding="utf-8") if path.exists() else ""
        lines = source.splitlines()
        header = f"[{section}]"
        start = next(
            (i for i, line in enumerate(lines) if line.strip() == header), None
        )
        if start is None:
            if lines and lines[-1]:
                lines.append("")
            lines.append(header)
            start = len(lines) - 1
        end = next(
            (
                i
                for i in range(start + 1, len(lines))
                if lines[i].strip().startswith("[")
            ),
            len(lines),
        )
        remaining = dict(values)
        replacement: list[str] = []
        for line in lines[start + 1 : end]:
            key = line.strip().partition("=")[0].strip()
            if key in remaining:
                value = remaining.pop(key)
                if value is not None:
                    replacement.append(
                        f"{key} = {json.dumps(value, ensure_ascii=False)}"
                    )
            else:
                replacement.append(line)
        for key, value in remaining.items():
            if value is not None:
                replacement.append(f"{key} = {json.dumps(value, ensure_ascii=False)}")
        output = "\n".join([*lines[: start + 1], *replacement, *lines[end:]]) + "\n"
        tomllib.loads(output)
        name = ""
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=path.parent, delete=False
            ) as tmp:
                name = tmp.name
                tmp.write(output)
                tmp.flush()
                os.fsync(tmp.fileno())
            Path(name).replace(path)
            if os.name != "nt":
                fd = os.open(path.parent, os.O_RDONLY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
        finally:
            if name:
                Path(name).unlink(missing_ok=True)
