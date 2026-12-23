"""Handler de artifacts — lista planos/specs/guias gravados pelo agente.

Reusa ``ArtifactMetadata`` (``src/types/documents.py``) e o layout em
disco produzido por ``create_artifact`` (``src/tools/fs.py``):

    <settings.vectora_home>/artifacts/<session_id>/<slug>.md
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import stat as stat_module
from datetime import UTC
from pathlib import Path
from typing import Annotated, Literal, TypedDict

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ValidationError

from backend.files.types.documents import (
    DEFAULT_ARTIFACT_TYPE,
    ArtifactIntegrity,
    ArtifactMetadata,
)
from backend.settings import settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/artifacts", tags=["artifacts"])


class ListArtifactsResponse(BaseModel):
    artifacts: list[ArtifactMetadata]


class ArtifactContent(BaseModel):
    title: str
    slug: str
    session_id: str
    created_at: str
    content: str
    artifact_type: str = DEFAULT_ARTIFACT_TYPE
    byte_size: int = 0
    sha256: str = ""
    retention_class: str = "run"


class _IntegrityFields(TypedDict):
    byte_size: int
    sha256: str
    retention_class: str


def _artifact_dirs(session_id: str) -> tuple[Path, ...]:
    """Diretórios atuais e legados, na ordem de precedência.

    Sessões podem conter artifacts criados antes e depois da troca do perfil
    local. Consultar só uma das raízes escondia os antigos assim que a nova
    raiz recebia qualquer arquivo para a mesma sessão.
    """
    safe = session_id.replace("/", "").replace("\\", "").replace("..", "")
    configured = settings.vectora_home / "artifacts" / safe
    legacy = Path.home() / ".vectora" / "artifacts" / safe
    # Deduplica quando o perfil ativo já é o diretório legado.
    return tuple(dict.fromkeys((configured, legacy)))


async def _require_session_owner(request: Request | None, session_id: str) -> None:
    """Require an authenticated owner before reading session artifacts."""
    # Direct callers used by local tooling/tests do not have an HTTP request;
    # routed requests always receive one from FastAPI and are enforced below.
    if request is None:
        return
    if not getattr(request.state, "user", None):
        raise HTTPException(status_code=401, detail="Não autenticado")
    from backend.conversations.http.handlers.threads import (
        _assert_existing_thread_ownership,
    )

    await _assert_existing_thread_ownership(session_id, request)


async def _workspace_plans_dir(session_id: str, request: Request | None) -> Path | None:
    """Resolve the local plan directory for the workspace attached to a thread."""
    if request is None:
        return None

    from backend.conversations.http.handlers.threads import _get_session_store, _user_id

    session_store = await _get_session_store()
    session = await session_store.get_session(session_id, user_id=_user_id(request))
    workspace_id = str(session.get("workspace_id") or "") if session else ""
    if not workspace_id:
        return None

    from backend.files.http.handlers.workspaces import require_workspace_access
    from backend.files.workspace.workspace import workspace_registry

    workspace = workspace_registry.get(workspace_id)
    if workspace is None:
        return None
    require_workspace_access(workspace_id, request)
    if workspace.transport != "local":
        return None

    try:
        workspace_root = Path(workspace.cwd).resolve(strict=True)
        plans_dir = workspace_root / ".vectora" / "plans"
        plans_stat = plans_dir.stat()
    except FileNotFoundError:
        return None
    except OSError as exc:
        logger.exception("Não foi possível acessar planos locais em %s", workspace.cwd)
        raise HTTPException(
            status_code=500,
            detail="Não foi possível ler os planos deste workspace.",
        ) from exc

    if not stat_module.S_ISDIR(plans_stat.st_mode):
        raise HTTPException(
            status_code=500,
            detail="O caminho de planos deste workspace não é uma pasta.",
        )
    try:
        resolved_plans_dir = plans_dir.resolve(strict=True)
        resolved_plans_dir.relative_to(workspace_root)
    except ValueError as exc:
        raise HTTPException(
            status_code=403,
            detail="A pasta de planos aponta para fora do workspace.",
        ) from exc
    except OSError as exc:
        logger.exception("Não foi possível resolver planos locais em %s", plans_dir)
        raise HTTPException(
            status_code=500,
            detail="Não foi possível ler os planos deste workspace.",
        ) from exc
    return resolved_plans_dir


def _workspace_plan_artifacts(
    plans_dir: Path, session_id: str
) -> list[ArtifactMetadata]:
    """Build metadata for regular Markdown plans stored in a local workspace."""
    try:
        paths = sorted(
            (
                path
                for path in plans_dir.iterdir()
                if path.suffix.lower() == ".md"
                and not path.is_symlink()
                and path.is_file()
            ),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        artifacts: list[ArtifactMetadata] = []
        for path in paths:
            stat = path.stat()
            preview = _read_preview(path)
            heading = next(
                (
                    line.lstrip("#").strip()
                    for line in (preview or "").splitlines()
                    if line.startswith("#")
                ),
                "",
            )
            artifacts.append(
                ArtifactMetadata(
                    title=heading or path.stem.replace("-", " ").strip(),
                    path=str(path),
                    session_id=session_id,
                    created_at=_format_mtime(stat.st_mtime),
                    artifact_type="workspace_plan",
                    content_preview=preview,
                    byte_size=stat.st_size,
                )
            )
        return artifacts
    except OSError as exc:
        logger.exception("Não foi possível listar planos locais em %s", plans_dir)
        raise HTTPException(
            status_code=500,
            detail="Não foi possível ler os planos deste workspace.",
        ) from exc


def _read_preview(path: Path, limit: int = 200) -> str | None:
    """Executa a operação  read preview."""
    try:
        with path.open("r", encoding="utf-8", errors="replace") as f:
            return f.read(limit + 1)[:limit]
    except OSError:
        return None


def _read_artifact_type(path: Path) -> str:
    """Lê o sidecar `{stem}.artifact_type` gravado por `create_artifact`
    (`tools/fs.py`). Artifacts legados (criados antes do campo existir) ou
    versões de histórico (`{slug}-N.md`) não têm sidecar — caem no default."""
    sidecar = path.with_suffix(".artifact_type")
    try:
        return sidecar.read_text(encoding="utf-8").strip() or DEFAULT_ARTIFACT_TYPE
    except OSError:
        return DEFAULT_ARTIFACT_TYPE


def _sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Executa a operação  sha256 file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_size), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_integrity(path: Path) -> _IntegrityFields:
    """Lê checksum persistido ou calcula integridade para artifacts legados."""
    sidecar = path.with_suffix(".artifact.json")
    try:
        raw = json.loads(sidecar.read_text(encoding="utf-8"))
        parsed = ArtifactIntegrity.model_validate(raw)
        return {
            "byte_size": parsed.byte_size,
            "sha256": parsed.sha256,
            "retention_class": parsed.retention_class,
        }
    except (OSError, ValueError, TypeError, ValidationError):
        pass
    try:
        return {
            "byte_size": path.stat().st_size,
            "sha256": _sha256_file(path),
            "retention_class": "run",
        }
    except OSError:
        return {"byte_size": 0, "sha256": "", "retention_class": "run"}


@router.get("/", response_model=ListArtifactsResponse)
async def list_artifacts(
    session_id: Annotated[str, Query()] = "",
    request: Request = None,  # ty: ignore[invalid-parameter-default]
) -> ListArtifactsResponse:
    """Lista os artifacts da sessão, mais novos primeiro."""
    if not session_id:
        return ListArtifactsResponse(artifacts=[])
    await _require_session_owner(request, session_id)

    bases = _artifact_dirs(session_id)
    existing_bases: list[Path] = []
    for base in bases:
        try:
            mode = base.stat().st_mode
        except FileNotFoundError:
            continue
        except OSError as exc:
            logger.exception("Não foi possível acessar artifacts em %s", base)
            raise HTTPException(
                status_code=500,
                detail="Não foi possível ler os artifacts desta conversa.",
            ) from exc
        if not stat_module.S_ISDIR(mode):
            raise HTTPException(
                status_code=500,
                detail="O caminho de artifacts desta conversa não é uma pasta.",
            )
        existing_bases.append(base)
    # A raiz configurada vem primeiro; o mesmo slug antigo nunca substitui o
    # arquivo atual, mas slugs que só existem na raiz legada continuam visíveis.
    markdown_by_slug: dict[str, ArtifactMetadata] = {}
    media_by_name: dict[str, ArtifactMetadata] = {}
    for base in existing_bases:
        try:
            files = sorted(
                (p for p in base.glob("*.md") if p.is_file()),
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )
            for path in files:
                if path.stem in markdown_by_slug:
                    continue
                stat = path.stat()
                title = path.stem.replace("-", " ").strip() or path.stem
                markdown_by_slug[path.stem] = ArtifactMetadata(
                    title=title,
                    path=str(path),
                    session_id=session_id,
                    created_at=_format_mtime(stat.st_mtime),
                    artifact_type=_read_artifact_type(path),
                    content_preview=_read_preview(path),
                    **_read_integrity(path),
                )
            for artifact in await asyncio.to_thread(_media_artifacts, base, session_id):
                media_by_name.setdefault(Path(artifact.path).name, artifact)
        except OSError as exc:
            logger.exception("Não foi possível ler artifacts em %s", base)
            raise HTTPException(
                status_code=500,
                detail="Não foi possível ler os artifacts desta conversa.",
            ) from exc

    workspace_plans: list[ArtifactMetadata] = []
    plans_dir = await _workspace_plans_dir(session_id, request)
    if plans_dir is not None:
        workspace_plans = _workspace_plan_artifacts(plans_dir, session_id)

    items = [
        *markdown_by_slug.values(),
        *media_by_name.values(),
        *workspace_plans,
    ]
    items.sort(key=lambda a: a.created_at, reverse=True)
    return ListArtifactsResponse(artifacts=items)


def _media_artifacts(base: Path, session_id: str) -> list[ArtifactMetadata]:
    """Imagem/áudio gerados por `tools/media.py`.

    Ficam em `media/` como binário, então não entram no `glob("*.md")` da
    listagem principal — sem isto, o arquivo existe em disco mas não aparece
    em lugar nenhum da interface, que era o ponto de gerar mídia.
    """
    media_dir = base / "media"
    if not media_dir.is_dir():
        return []

    found: list[ArtifactMetadata] = []
    try:
        files = [p for p in media_dir.iterdir() if p.is_file()]
    except OSError:
        return []

    for path in files:
        try:
            stat = path.stat()
        except OSError:
            continue
        found.append(
            ArtifactMetadata(
                title=path.stem.replace("-", " ").strip() or path.stem,
                path=str(path),
                session_id=session_id,
                created_at=_format_mtime(stat.st_mtime),
                artifact_type="media",
                # Binário não tem preview de texto — `None` em vez de tentar
                # decodificar bytes, que encheria a lista de lixo.
                content_preview=None,
                byte_size=stat.st_size,
                # Mídia não possui sidecar de integridade; listar não deve
                # reabrir e hashear payloads potencialmente grandes.
                sha256="",
                retention_class="run",
            )
        )
    return found


@router.get("/{slug}", response_model=ArtifactContent)
async def get_artifact(
    slug: str,
    session_id: Annotated[str, Query()],
    source: Annotated[Literal["artifact", "workspace_plan"], Query()] = "artifact",
    request: Request = None,  # ty: ignore[invalid-parameter-default]
) -> ArtifactContent:
    """Devolve o markdown completo de um artifact."""
    await _require_session_owner(request, session_id)
    safe_slug = slug.replace("/", "").replace("\\", "").replace("..", "")
    if source == "workspace_plan":
        plans_dir = await _workspace_plans_dir(session_id, request)
        if plans_dir is None:
            raise HTTPException(status_code=404, detail="Plano não encontrado.")
        path = plans_dir / f"{safe_slug}.md"
        if path.is_symlink() or not path.is_file():
            raise HTTPException(status_code=404, detail="Plano não encontrado.")
        try:
            resolved_path = path.resolve(strict=True)
            resolved_path.relative_to(plans_dir)
            content = resolved_path.read_text(encoding="utf-8", errors="replace")
            created = _format_mtime(resolved_path.stat().st_mtime)
        except ValueError as exc:
            raise HTTPException(
                status_code=403,
                detail="O plano aponta para fora do workspace.",
            ) from exc
        except OSError as exc:
            logger.exception("Não foi possível abrir o plano local %s", path)
            raise HTTPException(
                status_code=500,
                detail="Não foi possível abrir este plano. Tente novamente.",
            ) from exc
        return ArtifactContent(
            title=resolved_path.stem.replace("-", " ").strip(),
            slug=safe_slug,
            session_id=session_id,
            created_at=created,
            content=content,
            artifact_type="workspace_plan",
            **_read_integrity(resolved_path),
        )

    candidates = [base / f"{safe_slug}.md" for base in _artifact_dirs(session_id)]
    path = next(
        (candidate for candidate in candidates if candidate.is_file()), candidates[0]
    )

    if not path.exists() or not path.is_file():
        return ArtifactContent(
            title=safe_slug,
            slug=safe_slug,
            session_id=session_id,
            created_at="",
            content="",
        )

    try:
        content = path.read_text(encoding="utf-8", errors="replace")
        created = _format_mtime(path.stat().st_mtime)
    except OSError as exc:
        logger.exception("Não foi possível abrir o artifact %s", path)
        raise HTTPException(
            status_code=500,
            detail="Não foi possível abrir este artifact. Tente novamente.",
        ) from exc

    return ArtifactContent(
        title=safe_slug.replace("-", " ").strip() or safe_slug,
        slug=safe_slug,
        session_id=session_id,
        created_at=created,
        content=content,
        artifact_type=_read_artifact_type(path),
        **_read_integrity(path),
    )


def _safe_path_segment(value: str) -> str:
    """Mesma sanitização anti-traversal já usada em `_artifacts_dir`/
    `get_artifact` pro slug — aqui aplicada a `session_id` e `filename`."""
    return value.replace("/", "").replace("\\", "").replace("..", "")


@router.get("/{session_id}/media/{filename}")
async def get_media_artifact(
    session_id: str,
    filename: str,
    request: Request = None,  # ty: ignore[invalid-parameter-default]
) -> FileResponse:
    """Serve o binário de mídia gerada por `generate_image`/
    `text_to_speech`/`generate_video` (`tools/media.py::_persist`) — sem
    isso, as tools devolviam só um `path` de arquivo NO SERVIDOR, que o
    `<img src>`/link de download do chat não conseguem carregar. A URL
    servível (`tools/media.py::_media_url`) aponta exatamente pra cá."""
    await _require_session_owner(request, session_id)
    safe_session = _safe_path_segment(session_id)
    safe_filename = _safe_path_segment(filename)
    candidates = [
        base / "media" / safe_filename for base in _artifact_dirs(safe_session)
    ]
    path = next(
        (candidate for candidate in candidates if candidate.is_file()), candidates[0]
    )

    if not path.is_file():
        raise HTTPException(status_code=404, detail="mídia não encontrada")

    return FileResponse(path)


def _format_mtime(ts: float) -> str:
    """Executa a operação  format mtime."""
    from datetime import datetime

    return datetime.fromtimestamp(ts, tz=UTC).isoformat()
