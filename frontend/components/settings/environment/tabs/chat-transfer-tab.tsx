"use client";

/** Importa para a Vectora conversas feitas em outros agentes de código. */

import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { ChatExportSection } from "@/components/settings/environment/tabs/chat-export-section";
import {
  SettingsStack,
  SettingsTabHeader,
  settingsInputClass,
  settingsItemClass,
  settingsOptionClass,
  settingsScrollListClass,
} from "@/components/settings/primitives";
import { threadsQueryKey } from "@/lib/queries/threads";
import {
  importSessions,
  listTransferSessions,
  uploadTranscript,
  type ImportResult,
  type TransferSession,
  type TransferSource,
} from "@/lib/api/chat-transfer";
import { m } from "@/lib/paraglide/messages";
import { cn } from "@/lib/utils";

const SOURCE_NAMES: Record<TransferSource, string> = {
  claude_code: "Claude Code",
  codex: "Codex",
};

function keyOf(session: Pick<TransferSession, "source" | "session_id">) {
  return `${session.source}:${session.session_id}`;
}

function summary(results: ImportResult[]): string {
  const imported = results.filter((r) => r.status === "imported").length;
  const failed = results.filter((r) => r.status === "failed").length;
  return m.chat_transfer_result({
    imported,
    skipped: results.length - imported - failed,
    failed,
  });
}

export function ChatTransferTab() {
  const queryClient = useQueryClient();
  const [selected, setSelected] = useState<ReadonlySet<string>>(new Set());
  const [uploadSource, setUploadSource] =
    useState<TransferSource>("claude_code");
  const [progress, setProgress] = useState({ done: 0, total: 0 });
  const [processingPercent, setProcessingPercent] = useState(0);
  const sessions = useQuery({
    queryKey: ["chat-transfer", "sessions"],
    queryFn: listTransferSessions,
    retry: false,
  });

  const refreshData = async () => {
    await Promise.all([
      queryClient.refetchQueries({ queryKey: ["chat-transfer"] }),
      queryClient.refetchQueries({ queryKey: threadsQueryKey() }),
    ]);
  };
  const refresh = async () => {
    setSelected(new Set());
    await refreshData();
  };
  const importing = useMutation({
    mutationFn: async ({
      sessions: batch,
      reimport = false,
    }: {
      sessions: Pick<TransferSession, "source" | "session_id">[];
      reimport?: boolean;
    }) => {
      const imported: ImportResult[] = [];
      setProgress({ done: 0, total: batch.length });
      setProcessingPercent(1);
      for (const session of batch) {
        setProcessingPercent(1);
        const [result] = await importSessions([session], reimport);
        imported.push(result);
        setProgress((current) => ({ ...current, done: current.done + 1 }));
        setProcessingPercent(0);
        // Atualiza a descoberta e a sidebar imediatamente, sem aguardar o
        // restante do lote. A seleção permanece intacta até o lote terminar.
        await refreshData();
      }
      return imported;
    },
    onSuccess: refresh,
    onSettled: () => setProgress({ done: 0, total: 0 }),
  });
  const uploading = useMutation({
    mutationFn: async (file: File) => [
      await uploadTranscript(uploadSource, await file.text()),
    ],
    onSuccess: refresh,
  });

  const pending = (sessions.data ?? []).filter((s) => !s.imported);
  const chosen = pending.filter((s) => selected.has(keyOf(s)));
  const allPendingSelected =
    pending.length > 0 &&
    pending.every((session) => selected.has(keyOf(session)));
  const busy = importing.isPending || uploading.isPending;
  const results = importing.data ?? uploading.data;
  const failure = importing.error ?? uploading.error;
  const completedPercent =
    progress.total > 0
      ? Math.min(100, Math.round((progress.done / progress.total) * 100))
      : 0;
  const importPercent = Math.max(completedPercent, processingPercent);

  useEffect(() => {
    if (!importing.isPending) return;
    const timer = window.setInterval(() => {
      setProcessingPercent((current) => Math.min(95, current + 1));
    }, 1000);
    return () => window.clearInterval(timer);
  }, [importing.isPending]);

  function toggle(key: string) {
    setSelected((current) => {
      const next = new Set(current);
      if (!next.delete(key)) next.add(key);
      return next;
    });
  }

  return (
    <SettingsStack>
      <SettingsTabHeader
        title={m.chat_transfer_title()}
        description={m.chat_transfer_description()}
      />

      {sessions.isPending && (
        <p className="flex items-center gap-2 text-xs text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
          {m.chat_transfer_loading()}
        </p>
      )}
      {sessions.error && (
        <p className="text-xs text-destructive">{sessions.error.message}</p>
      )}
      {busy && (
        <div
          role="status"
          aria-live="polite"
          className="space-y-2 rounded-lg border border-info/40 bg-info/10 p-3 text-xs text-info"
        >
          <div className="flex items-center gap-2">
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            <span>
              {importing.isPending
                ? `${m.chat_transfer_importing({
                    done: progress.done,
                    total: progress.total,
                  })} ${importPercent}%`
                : m.chat_transfer_uploading()}
            </span>
          </div>
          {importing.isPending && (
            <div
              role="progressbar"
              aria-label={m.chat_transfer_title()}
              aria-valuemin={0}
              aria-valuemax={100}
              aria-valuenow={importPercent}
              className="h-2 w-full overflow-hidden rounded-full bg-info/20"
            >
              <div
                className="h-full rounded-full bg-info transition-[width] duration-300 ease-out"
                style={{ width: `${importPercent}%` }}
              />
            </div>
          )}
        </div>
      )}
      {sessions.data?.length === 0 && (
        <p className="rounded-lg border border-dashed border-border p-4 text-xs text-muted-foreground">
          {m.chat_transfer_empty()}
        </p>
      )}
      {!!sessions.data?.length && (
        <div className="space-y-3">
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              variant="outline"
              disabled={importing.isPending || pending.length === 0}
              aria-pressed={allPendingSelected}
              onClick={() =>
                setSelected(
                  allPendingSelected ? new Set() : new Set(pending.map(keyOf)),
                )
              }
            >
              {allPendingSelected
                ? m.chat_transfer_deselect_all()
                : m.chat_transfer_select_all()}
            </Button>
            <Button
              size="sm"
              disabled={importing.isPending || chosen.length === 0}
              onClick={() => importing.mutate({ sessions: chosen })}
            >
              {m.chat_transfer_import({ count: chosen.length })}
            </Button>
          </div>
          <ul className={cn("space-y-2", settingsScrollListClass)}>
            {sessions.data.map((session) => (
              <li key={keyOf(session)} className={settingsItemClass}>
                <label className={cn(settingsOptionClass, "px-3 py-2")}>
                  <input
                    type="checkbox"
                    disabled={importing.isPending || session.imported}
                    checked={session.imported || selected.has(keyOf(session))}
                    onChange={() => toggle(keyOf(session))}
                  />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate">{session.title}</span>
                    <span className="block truncate text-muted-foreground">
                      {SOURCE_NAMES[session.source]} · {session.cwd}
                    </span>
                  </span>
                  {session.imported && (
                    <div className="flex items-center gap-2">
                      <span className="text-muted-foreground">
                        {m.chat_transfer_imported()}
                      </span>
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={busy}
                        onClick={() =>
                          importing.mutate({
                            sessions: [session],
                            reimport: true,
                          })
                        }
                      >
                        {m.chat_transfer_reimport()}
                      </Button>
                    </div>
                  )}
                </label>
              </li>
            ))}
          </ul>
        </div>
      )}

      <div className="space-y-2">
        <p className="text-sm font-medium">{m.chat_transfer_upload_title()}</p>
        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label={m.chat_transfer_upload_source()}
            className={settingsInputClass}
            value={uploadSource}
            onChange={(event) =>
              setUploadSource(event.target.value as TransferSource)
            }
          >
            {Object.entries(SOURCE_NAMES).map(([value, name]) => (
              <option key={value} value={value}>
                {name}
              </option>
            ))}
          </select>
          <input
            type="file"
            accept=".jsonl"
            aria-label={m.chat_transfer_upload_file()}
            className="text-xs"
            disabled={busy}
            onChange={(event) => {
              const file = event.target.files?.[0];
              event.target.value = "";
              if (!file) return;
              importing.reset();
              uploading.mutate(file);
            }}
          />
        </div>
      </div>

      {results && <p className="text-xs text-success">{summary(results)}</p>}
      {failure && <p className="text-xs text-destructive">{failure.message}</p>}

      <ChatExportSection />
    </SettingsStack>
  );
}
