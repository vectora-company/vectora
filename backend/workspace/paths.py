"""Canonical filesystem locations for user workspaces."""

from __future__ import annotations

import os
import shlex
import sys
from pathlib import Path


def documents_directory(home: Path) -> Path:
    """Return the user's configured Documents directory.

    Linux desktop environments publish this location in the XDG user-dir
    configuration. Parse only the assignment value; never source the file as
    shell code. Other platforms retain the conventional ``Documents`` folder.
    """
    if sys.platform == "linux":
        config_home = os.environ.get("XDG_CONFIG_HOME")
        config_dir = Path(config_home).expanduser() if config_home else home / ".config"
        if not config_dir.is_absolute():
            config_dir = home / ".config"
        user_dirs_file = config_dir / "user-dirs.dirs"
        try:
            lines = user_dirs_file.read_text(encoding="utf-8").splitlines()
        except OSError:
            lines = []
        for line in lines:
            key, separator, value = line.partition("=")
            if key.strip() != "XDG_DOCUMENTS_DIR" or not separator:
                continue
            try:
                parsed = shlex.split(value, comments=True, posix=True)
            except ValueError:
                break
            if len(parsed) != 1:
                break
            configured = (
                parsed[0].replace("${HOME}", str(home)).replace("$HOME", str(home))
            )
            documents = Path(configured).expanduser()
            if documents.is_absolute():
                return documents.resolve()
            break
    return (home / "Documents").resolve()


def default_workspaces_root(home: Path) -> Path:
    """Return the one default root used for creating and authorizing workspaces."""
    configured = os.environ.get("VECTORA_WORKSPACES_ROOT")
    if configured:
        return Path(configured).expanduser().resolve()
    return documents_directory(home) / "vectora"
