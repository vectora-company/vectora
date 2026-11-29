"use client";

/** Exporta uma conversa do Vectora para outro agente ou para Markdown. */

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { settingsInputClass } from "@/components/settings/primitives";
import {
  downloadThreadExport,
  type ExportFormat,
} from "@/lib/api/chat-transfer";
import { m } from "@/lib/paraglide/messages";
import { useThreadsQuery } from "@/lib/queries/threads";
import { useAuthStore } from "@/lib/stores/auth-store";
import { cn } from "@/lib/utils";

export function ChatExportSection() {
  const userId = useAuthStore((state) => state.user?.id);
  const threads = useThreadsQuery(userId).data ?? [];
  const [threadId, setThreadId] = useState("");
  const [format, setFormat] = useState<ExportFormat>("claude_code");
  const exporting = useMutation({
    mutationFn: () => downloadThreadExport(threadId, format),
  });
  const formats: [ExportFormat, string][] = [
    ["claude_code", "Claude Code"],
    ["codex", "Codex"],
    ["markdown", "Markdown"],
  ];

  return (
    <div className="space-y-2">
      <p className="text-sm font-medium">{m.chat_transfer_export_title()}</p>
      <p className="text-xs text-muted-foreground">
        {m.chat_transfer_export_description()}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <select
          aria-label={m.chat_transfer_export_thread()}
          className={cn(settingsInputClass, "min-w-0 max-w-xs flex-1")}
          value={threadId}
          onChange={(event) => setThreadId(event.target.value)}
        >
          <option value="">{m.chat_transfer_export_thread()}</option>
          {threads.map((thread) => (
            <option key={thread.thread_id} value={thread.thread_id}>
              {thread.metadata.title || thread.thread_id}
            </option>
          ))}
        </select>
        <select
          aria-label={m.chat_transfer_export_format()}
          className={settingsInputClass}
          value={format}
          onChange={(event) => setFormat(event.target.value as ExportFormat)}
        >
          {formats.map(([value, name]) => (
            <option key={value} value={value}>
              {name}
            </option>
          ))}
        </select>
        <Button
          size="sm"
          disabled={!threadId || exporting.isPending}
          onClick={() => exporting.mutate()}
        >
          {m.chat_transfer_export_button()}
        </Button>
      </div>
      {exporting.error && (
        <p className="text-xs text-destructive">{exporting.error.message}</p>
      )}
    </div>
  );
}
