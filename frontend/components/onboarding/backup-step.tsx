"use client";

import { useEffect, useState } from "react";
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
type BackupState =
  | { kind: "choose"; error?: boolean }
  | {
      kind: "preview";
      preview: VectoraBackupPreview;
      selected: Category[];
      error?: boolean;
    }
  | { kind: "restored"; preview: VectoraBackupPreview };

interface BackupStepProps {
  onValidityChange?: (valid: boolean) => void;
}

/** A seleção e a leitura de arquivos começam somente por ação explícita. */
export function BackupStep({ onValidityChange }: BackupStepProps) {
  const [available, setAvailable] = useState(false);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [state, setState] = useState<BackupState>({ kind: "choose" });

  useEffect(() => {
    if (!window.vectora?.backupInspect || !window.vectora.backupRestore) return;
    const controller = new AbortController();
    void fetch("/protocol/capabilities", {
      credentials: "include",
      signal: controller.signal,
    })
      .then((response) => (response.ok ? response.json() : null))
      .then((data: unknown) => {
        const parsed = CapabilitiesSchema.safeParse(data);
        if (!controller.signal.aborted && parsed.success) {
          setAvailable(
            parsed.data.capabilities.some(
              (entry) =>
                entry.id === "storage.backup" &&
                entry.implemented &&
                entry.installed === true,
            ),
          );
        }
      })
      .catch(() => {});
    return () => controller.abort();
  }, []);

  useEffect(() => {
    onValidityChange?.(!busy);
  }, [busy, onValidityChange]);

  async function inspect(path: string) {
    setBusy(true);
    setState({ kind: "choose" });
    try {
      const preview = await window.vectora?.backupInspect?.(path);
      if (!preview?.compatible || preview.storage_mode !== "lite")
        throw new Error("Incompatible backup");
      const selected = RESTORABLE_CATEGORIES.filter(
        (key) => key in preview.categories,
      );
      if (!selected.length) throw new Error("No restorable categories");
      setState({ kind: "preview", preview, selected });
    } catch {
      setState({ kind: "choose", error: true });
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
      setState({ ...state, error: true });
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

  if (!available)
    return (
      <p className="text-sm text-muted-foreground">
        {m.onboarding_backup_unavailable()}
      </p>
    );

  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">
        {m.onboarding_backup_optional_body()}
      </p>
      {state.kind === "preview" && (
        <div
          className="space-y-2"
          role="group"
          aria-label={m.onboarding_backup_title()}
        >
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
        <p role="status" className="text-sm text-green-600">
          {m.onboarding_backup_success()}
        </p>
      )}
      {(state.kind === "choose" || state.kind === "preview") && state.error && (
        <p role="alert" className="text-sm text-destructive">
          {m.onboarding_backup_error()}
        </p>
      )}
      <button
        type="button"
        disabled={busy}
        onClick={() => setPickerOpen(true)}
        className="inline-flex items-center gap-2 rounded-md border border-border px-3 py-2 text-sm hover:bg-muted disabled:opacity-60"
      >
        {busy ? (
          <Loader2 className="h-4 w-4 animate-spin" />
        ) : (
          <FolderOpen className="h-4 w-4" aria-hidden="true" />
        )}
        {m.onboarding_backup_select()}
      </button>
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
