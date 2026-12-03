"""Sessões do Claude Code e do Codex guardadas nesta máquina."""

from __future__ import annotations

import itertools
import json
import logging
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from backend.services.chat_transfer.model import Conversation, TransferSource
from backend.services.chat_transfer.parsers import (
    TranscriptError,
    parse_transcript,
)
from backend.vtypes.contracts import object_or_empty, text_or_empty

logger = logging.getLogger(__name__)

#: Maior transcrição aceita por envio de arquivo.
MAX_UPLOAD_BYTES = 64 * 1024 * 1024
#: Sessões listadas por agente, das mais recentes para as mais antigas.
_LIST_LIMIT = 200
#: Linhas lidas para descrever uma sessão sem carregar o arquivo inteiro.
_SUMMARY_LINES = 400


@dataclass(frozen=True, slots=True)
class LocalSession:
    source: TransferSource
    session_id: str
    title: str
    cwd: str
    updated_at: str
    path: Path


def claude_home() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def codex_home() -> Path:
    return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")


def _session_files(source: TransferSource) -> list[Path]:
    if source == "claude_code":
        found = list((claude_home() / "projects").glob("*/*.jsonl"))
    else:
        root = codex_home()
        found = [
            *(root / "sessions").glob("**/*.jsonl"),
            *(root / "archived_sessions").glob("**/*.jsonl"),
        ]
    root = (claude_home() if source == "claude_code" else codex_home()).resolve()
    # Um link simbólico não pode levar a leitura para fora da pasta do agente.
    return [p for p in found if p.is_file() and p.resolve().is_relative_to(root)]


def _codex_titles() -> dict[str, str]:
    index = codex_home() / "session_index.jsonl"
    titles: dict[str, str] = {}
    if not index.is_file():
        return titles
    for line in index.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            record = object_or_empty(json.loads(line))
        except ValueError:
            continue
        name = text_or_empty(record.get("thread_name"))
        if name:
            titles[text_or_empty(record.get("id"))] = name
    return titles


def _summarize(source: TransferSource, path: Path) -> LocalSession | None:
    with path.open(encoding="utf-8", errors="replace") as stream:
        head = "".join(itertools.islice(stream, _SUMMARY_LINES))
    try:
        conversation = parse_transcript(source, head)
    except TranscriptError:
        return None
    modified = datetime.fromtimestamp(path.stat().st_mtime, UTC).isoformat()
    return LocalSession(
        source=source,
        session_id=conversation.session_id,
        title=conversation.title,
        cwd=conversation.cwd,
        updated_at=modified,
        path=path,
    )


def list_local_sessions(source: TransferSource) -> list[LocalSession]:
    """As sessões mais recentes de `source` que contêm uma conversa."""
    files = sorted(
        _session_files(source), key=lambda p: p.stat().st_mtime, reverse=True
    )
    titles = _codex_titles() if source == "codex" else {}
    sessions: dict[str, LocalSession] = {}
    for path in files:
        if len(sessions) >= _LIST_LIMIT:
            break
        try:
            summary = _summarize(source, path)
        except OSError:
            logger.warning("chat_transfer: não foi possível ler %s", path)
            continue
        if summary is None or summary.session_id in sessions:
            continue
        if title := titles.get(summary.session_id):
            summary = LocalSession(
                source=source,
                session_id=summary.session_id,
                title=title,
                cwd=summary.cwd,
                updated_at=summary.updated_at,
                path=path,
            )
        sessions[summary.session_id] = summary
    return list(sessions.values())


def load_conversation(session: LocalSession) -> Conversation:
    """A conversa completa, lida linha a linha: sessões longas passam de
    centenas de megabytes, quase tudo em registros que não são importados."""
    with session.path.open(encoding="utf-8", errors="replace") as stream:
        return parse_transcript(session.source, stream)
