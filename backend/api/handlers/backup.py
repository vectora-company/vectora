"""Endpoints internos para o wizard local de reinstalação.

Somente o processo Electron, por meio do token efêmero entregue no spawn do
backend, pode pedir inspeção ou importação. O renderer nunca envia caminhos de
destino e a confirmação é obrigatória para publicar dados.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import os
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, Field, field_validator

from backend.services.maintenance import maintenance_bypass, maintenance_window
from backend.settings import settings
from backend.storage.backup_manifest import (
    BackupPreview,
    inspect_backup,
    restore_backup,
    restore_snapshots,
    snapshot_targets,
)
from backend.vtypes.api import BackupPreviewPayload

router = APIRouter(prefix="/storage/backup", tags=["backup"])
_restore_lock = asyncio.Lock()


class InspectBackupRequest(BaseModel):
    archive_path: str = Field(min_length=1)


OnboardingBackupCategory = Literal["workspaces", "threads", "memories", "artifacts"]


class RestoreBackupRequest(BaseModel):
    archive_path: str = Field(min_length=1)
    categories: list[OnboardingBackupCategory] = Field(min_length=1)
    confirmed: bool = False

    @field_validator("categories")
    @classmethod
    def reject_duplicate_categories(
        cls, categories: list[OnboardingBackupCategory]
    ) -> list[OnboardingBackupCategory]:
        if len(categories) != len(set(categories)):
            raise ValueError("categorias duplicadas não são permitidas")
        return categories


def _require_desktop_bridge(token: str | None) -> None:
    expected = os.getenv("VECTORA_DESKTOP_BRIDGE_TOKEN", "")
    if not expected or token is None or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=403, detail="ponte local não autorizada")


def _require_onboarding_archive(archive_path: str) -> None:
    if Path(archive_path).suffix.lower() != ".zip":
        raise HTTPException(
            status_code=400,
            detail="somente backups ZIP são aceitos no onboarding",
        )


def _preview_payload(preview: BackupPreview) -> BackupPreviewPayload:
    return {
        "version": preview.version,
        "app_version": preview.app_version,
        "size_bytes": preview.size_bytes,
        "categories": preview.categories,
        "compatible": preview.compatible,
        "storage_mode": preview.storage_mode,
        "results": preview.results,
    }


@router.post("/inspect")
async def inspect_local_backup(
    payload: InspectBackupRequest,
    x_vectora_desktop_bridge: Annotated[str | None, Header()] = None,
) -> BackupPreviewPayload:
    """Inspeciona arquivo escolhido pelo diálogo nativo sem escrever estado."""
    _require_desktop_bridge(x_vectora_desktop_bridge)
    _require_onboarding_archive(payload.archive_path)
    return _preview_payload(inspect_backup(payload.archive_path))


@router.post("/restore")
async def restore_local_backup(
    payload: RestoreBackupRequest,
    x_vectora_desktop_bridge: Annotated[str | None, Header()] = None,
) -> BackupPreviewPayload:
    """Importa categorias confirmadas usando o banco configurado no backend."""
    _require_desktop_bridge(x_vectora_desktop_bridge)
    _require_onboarding_archive(payload.archive_path)
    if not payload.confirmed:
        raise HTTPException(status_code=400, detail="confirmação explícita necessária")
    db_path = settings.db_file or settings.vectora_home / "data" / "backend.db"
    selected: set[str] = set(payload.categories)
    from backend.api.handlers import threads
    from backend.rbac import auth
    from backend.services import agent_factory

    async with _restore_lock, maintenance_window():
        # Todos os consumidores mantêm conexões no mesmo conjunto de arquivos.
        # Fechá-los antes da promoção evita handles antigos apontando para o
        # inode anterior (especialmente no Windows).
        snapshots = snapshot_targets(
            db_path,
            selected,
            boundary=(
                db_path.parent.parent
                if db_path.parent.name == "data"
                else db_path.parent
            ),
        )

        async def reopen_consumers() -> None:
            async with maintenance_bypass():
                await threads.ensure_sessions_table()
                await auth._get_db()
                await agent_factory.awarm(strict=True)

        try:
            await agent_factory.aclose(strict=True)
            await threads.close_db()
            await auth.close_db()
            preview = restore_backup(payload.archive_path, db_path, selected)
            await reopen_consumers()
            return _preview_payload(preview)
        except Exception:
            # Se a promoção terminou, mas algum consumidor não reabriu, volta
            # todos os arquivos ao snapshot anterior antes de reabrir o estado.
            with contextlib.suppress(Exception):
                await agent_factory.aclose(strict=True)
            with contextlib.suppress(Exception):
                await threads.close_db()
            with contextlib.suppress(Exception):
                await auth.close_db()
            restore_snapshots(
                snapshots,
                boundary=(
                    db_path.parent.parent
                    if db_path.parent.name == "data"
                    else db_path.parent
                ),
                artifact_roots=(
                    (
                        (
                            db_path.parent.parent
                            if db_path.parent.name == "data"
                            else db_path.parent
                        )
                        / "artifacts",
                    )
                    if "artifacts" in selected
                    else ()
                ),
            )
            with contextlib.suppress(Exception):
                await reopen_consumers()
            raise
