"use client";

import { useEffect, useRef, useState } from "react";
import { FolderOpen, Loader2 } from "lucide-react";
import { FileManagerDialog } from "@/components/files/file-manager-dialog";
import { CapabilitiesSchema } from "@/lib/contracts/protocol-v1";
import { m } from "@/lib/paraglide/messages";
import type { VectoraBackupPreview } from "@/lib/types/vectora-bridge";

const RESTORABLE_CATEGORIES = [
  "workspaces",
  "threads",
  "memories",
  "artifacts",
] as const;
type Category = (typeof RESTORABLE_CATEGORIES)[number];
type BackupError = "invalid" | "incompatible" | "no-categories" | "restore";
type BackupState =
  | { kind: "choose"; error?: BackupError }
  | {
      kind: "preview";
      preview: VectoraBackupPreview;
      selected: Category[];
      error?: BackupError;
    }
  | { kind: "restored"; preview: VectoraBackupPreview };

interface BackupStepProps {
  onValidityChange?: (valid: boolean) => void;
}

/** Disponibilidade completa da capability, sem oferecer ação não autorizada. */
export function useBackupImportAvailable(enabled: boolean): boolean {
  const [available, setAvailable] = useState(false);

  useEffect(() => {
    if (
      !enabled ||
      !window.vectora?.backupInspect ||
      !window.vectora.backupRestore
    ) {
      setAvailable(false);
      return;
    }
    const controller = new AbortController();
    void fetch("/protocol/capabilities", {
      credentials: "include",
      signal: controller.signal,
    })
      .then((response) => (response.ok ? response.json() : null))
      .then((data: unknown) => {
        const parsed = CapabilitiesSchema.safeParse(data);
        if (!controller.signal.aborted) {
          setAvailable(
            parsed.success &&
              parsed.data.capabilities.some(
                (entry) =>
                  entry.id === "storage.backup" &&
                  entry.implemented &&
                  entry.installed === true &&
                  entry.configured === true &&
                  entry.authorized === true,
              ),
          );
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setAvailable(false);
      });
    return () => controller.abort();
  }, [enabled]);

  return available;
}

function formatBackupSize(sizeBytes: number): string {
  if (sizeBytes < 1024) return `${sizeBytes} B`;
  if (sizeBytes < 1024 * 1024) return `${Math.round(sizeBytes / 1024)} KB`;
  return `${(sizeBytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** A seleção e a leitura de arquivos começam somente por ação explícita. */
export function BackupStep({ onValidityChange }: BackupStepProps) {
  const available = useBackupImportAvailable(true);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [state, setState] = useState<BackupState>({ kind: "choose" });
  const previewRef = useRef<HTMLDivElement>(null);
  const statusRef = useRef<HTMLParagraphElement>(null);
  const errorRef = useRef<HTMLParagraphElement>(null);

  useEffect(() => {
    onValidityChange?.(!busy);
  }, [busy, onValidityChange]);

  useEffect(() => {
    if (state.kind === "preview" && !state.error) previewRef.current?.focus();
    if (state.kind === "restored") statusRef.current?.focus();
    if (state.kind !== "restored" && state.error) errorRef.current?.focus();
  }, [state]);

  async function inspect(path: string) {
    setBusy(true);
    setState({ kind: "choose" });
    try {
      const preview = await window.vectora?.backupInspect?.(path);
      if (!preview) throw new Error("invalid");
      if (!preview.compatible || preview.storage_mode !== "lite") {
        setState({ kind: "choose", error: "incompatible" });
        return;
      }
      const selected = RESTORABLE_CATEGORIES.filter(
        (key) => key in preview.categories,
      );
      if (!selected.length) {
        setState({ kind: "choose", error: "no-categories" });
        return;
      }
      setState({ kind: "preview", preview, selected });
    } catch {
      setState({ kind: "choose", error: "invalid" });
    } finally {
      setBusy(false);
    }
  }

  async function restore() {
    if (state.kind !== "preview" || !state.selected.length || busy) return;
    setBusy(true);
    try {
      const result = await window.vectora?.backupRestore?.(state.selected);
      if (!result) throw new Error("Restore failed");
      setState({ kind: "restored", preview: result });
    } catch {
      setState({ ...state, error: "restore" });
    } finally {
      setBusy(false);
    }
  }

  const labels: Record<Category, () => string> = {
    workspaces: m.onboarding_backup_category_workspaces,
    threads: m.onboarding_backup_category_threads,
    memories: m.onboarding_backup_category_memories,
    artifacts: m.onboarding_backup_category_artifacts,
  };
  const errorMessages: Record<BackupError, () => string> = {
    invalid: m.onboarding_backup_error_invalid,
    incompatible: m.onboarding_backup_error_incompatible,
    "no-categories": m.onboarding_backup_error_no_categories,
    restore: m.onboarding_backup_error,
  };

  if (!available) return null;

  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">
        {m.onboarding_backup_optional_body()}
      </p>
      {state.kind === "preview" && (
        <div
          ref={previewRef}
          tabIndex={-1}
          className="space-y-2 outline-none"
          role="group"
          aria-label={m.onboarding_backup_title()}
        >
          <p className="text-xs text-muted-foreground">
            {m.onboarding_backup_preview_meta({
              appVersion: state.preview.app_version,
              version: state.preview.version,
              size: formatBackupSize(state.preview.size_bytes),
            })}
          </p>
          {RESTORABLE_CATEGORIES.filter(
            (key) => key in state.preview.categories,
          ).map((key) => (
            <label
              key={key}
              className="flex items-center gap-2 rounded-md border border-border p-2 text-sm"
            >
              <input
                type="checkbox"
                checked={state.selected.includes(key)}
                disabled={busy}
                onChange={(event) =>
                  setState({
                    ...state,
                    selected: event.target.checked
                      ? [...state.selected, key]
                      : state.selected.filter((item) => item !== key),
                  })
                }
              />
              <span className="flex-1">{labels[key]()}</span>
              <span className="text-muted-foreground">
                {m.onboarding_backup_count({
                  n: state.preview.categories[key]!,
                })}
              </span>
            </label>
          ))}
          <button
            type="button"
            disabled={busy || !state.selected.length}
            onClick={() => void restore()}
            className="rounded-md bg-primary px-3 py-2 text-sm text-primary-foreground disabled:opacity-60"
          >
            {m.onboarding_backup_import()}
          </button>
        </div>
      )}
      {state.kind === "restored" && (
        <p
          ref={statusRef}
          tabIndex={-1}
          role="status"
          className="text-sm text-green-600 outline-none"
        >
          {m.onboarding_backup_success()}
        </p>
      )}
      {(state.kind === "choose" || state.kind === "preview") && state.error && (
        <p
          ref={errorRef}
          tabIndex={-1}
          role="alert"
          className="text-sm text-destructive outline-none"
        >
          {errorMessages[state.error]()}
        </p>
      )}
      {state.kind !== "restored" && (
        <button
          type="button"
          disabled={busy}
          aria-busy={busy}
          onClick={() => setPickerOpen(true)}
          className="inline-flex items-center gap-2 rounded-md border border-border px-3 py-2 text-sm hover:bg-muted disabled:opacity-60"
        >
          {busy ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              <span className="sr-only">{m.onboarding_backup_loading()}</span>
            </>
          ) : (
            <FolderOpen className="h-4 w-4" aria-hidden="true" />
          )}
          {m.onboarding_backup_select()}
        </button>
      )}
      <FileManagerDialog
        open={pickerOpen}
        onOpenChange={setPickerOpen}
        selection="file"
        acceptExtensions={["zip"]}
        onSelect={(path) => void inspect(path)}
      />
    </div>
  );
}
