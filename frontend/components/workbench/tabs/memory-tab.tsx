"use client";

/**
 * MemoryTab — "Memória da sessão": o que a Vectora está recuperando e já sabe.
 *
 * Estilo deep research: uma timeline de **atividade** (indexações RAG em
 * progresso e buscas/fetch web em andamento) seguida do **contexto recuperado**
 * (trechos da base de conhecimento + resultados web) em pílulas expansíveis.
 */

import { MemoriesPanel } from "@/components/workbench/tabs/memories-panel";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  Brain,
  ChevronRight,
  Database,
  Folder,
  Globe,
  Loader2,
  Plus,
  Search,
  Trash2,
} from "lucide-react";
import { useThreadMessages } from "@/lib/hooks/chat/use-thread-messages";
import { useRagJobsStore } from "@/lib/stores/rag-jobs-store";
import { useWorkspacesStore } from "@/lib/stores/workspaces-store";
import { MarkdownView } from "@/components/workbench/markdown-view";
import { Switch } from "@/components/ui/switch";
import { WorkspaceTrustDialog } from "@/components/sidebar/workspace-trust-dialog";
import {
  RagSettingsButton,
  useRagSettings,
} from "@/components/workbench/rag-settings-panel";
import { WorkbenchSettingsSurface } from "@/components/workbench/settings/workbench-settings-surface";
import { memorySettings } from "@/components/workbench/settings/workbench-settings-registry";
import { m } from "@/lib/paraglide/messages";
import { WorkbenchEmpty, WorkbenchSection } from "../primitives";
import { useConfirm } from "@/components/ui/use-confirm";

interface RagBucketEntry {
  id: string;
  name: string;
  description_md: string;
  source_path: string | null;
  created_at: string;
  active: boolean;
}

/** Painel de buckets do workspace — lista + toggle ativo/inativo + remover +
 * atalho pra indexar pasta nova sem depender do composer de chat
 * (`GET/PATCH/DELETE /workspaces/{id}/rag/buckets`). */
function useWorkspaceRagBuckets(workspaceId: string | undefined) {
  const [buckets, setBuckets] = useState<RagBucketEntry[]>([]);
  const [loaded, setLoaded] = useState(false);

  const refetch = useCallback(() => {
    if (!workspaceId) {
      setBuckets([]);
      setLoaded(true);
      return;
    }
    setLoaded(false);
    fetch(`/workspaces/${encodeURIComponent(workspaceId)}/rag/buckets`)
      .then((r) => {
        if (!r.ok) throw new Error(`Erro ${r.status}`);
        return r.json();
      })
      .then((data: RagBucketEntry[]) => {
        setBuckets(Array.isArray(data) ? data : []);
        setLoaded(true);
      })
      .catch(() => {
        setBuckets([]);
        setLoaded(false);
      });
  }, [workspaceId]);

  // Busca de dados ao montar (I/O de rede), não estado derivado de prop —
  // uso correto de efeito, ver justificativa em use-context-graph.ts.
  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect
    refetch();
  }, [refetch]);

  return { buckets, loaded, refetch };
}

function BucketsPanel({
  onContentChange,
}: {
  onContentChange: (count: number, loaded: boolean) => void;
}) {
  const { confirm, dialog } = useConfirm();
  const workspaceId = useWorkspacesStore((s) => s.getActive()?.id);
  const { buckets, loaded, refetch } = useWorkspaceRagBuckets(workspaceId);
  const [ingestOpen, setIngestOpen] = useState(false);

  useEffect(() => {
    onContentChange(buckets.length, loaded);
  }, [buckets.length, loaded, onContentChange]);

  async function handleToggle(bucketId: string, active: boolean) {
    if (!workspaceId) return;
    await fetch(
      `/workspaces/${encodeURIComponent(workspaceId)}/rag/buckets/${encodeURIComponent(bucketId)}`,
      {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ active }),
      },
    );
    refetch();
  }

  async function handleRemove(bucketId: string) {
    if (!workspaceId) return;
    if (
      !(await confirm({
        message: m.workbench_memory_buckets_remove_confirm(),
        variant: "destructive",
      }))
    )
      return;
    await fetch(
      `/workspaces/${encodeURIComponent(workspaceId)}/rag/buckets/${encodeURIComponent(bucketId)}`,
      { method: "DELETE" },
    );
    refetch();
  }

  if (!workspaceId) return null;

  return (
    <section className="space-y-1.5">
      <div className="flex items-center justify-between">
        <h3 className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
          <Folder className="h-3 w-3" />
          {m.workbench_memory_buckets_title()}
        </h3>
        <button
          type="button"
          onClick={() => setIngestOpen(true)}
          className="flex items-center gap-1 text-[10px] text-primary hover:underline"
        >
          <Plus className="h-3 w-3" />
          {m.workbench_memory_buckets_index_button()}
        </button>
      </div>
      {buckets.length > 0 &&
        buckets.map((bucket) => (
          <div
            key={bucket.id}
            className="flex items-center gap-2 rounded-lg border border-border/60 bg-card/30 px-2.5 py-2"
          >
            <div className="min-w-0 flex-1">
              <p className="truncate text-xs font-medium text-foreground">
                {bucket.name}
              </p>
              {bucket.source_path && (
                <p className="truncate text-[10px] text-muted-foreground">
                  {bucket.source_path}
                </p>
              )}
            </div>
            <Switch
              checked={bucket.active}
              onCheckedChange={(checked) =>
                void handleToggle(bucket.id, checked)
              }
            />
            <button
              type="button"
              onClick={() => void handleRemove(bucket.id)}
              aria-label={m.workbench_memory_buckets_remove()}
              className="shrink-0 rounded p-1 text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
            >
              <Trash2 className="h-3.5 w-3.5" />
            </button>
          </div>
        ))}
      <WorkspaceTrustDialog
        open={ingestOpen}
        onOpenChange={(open) => {
          setIngestOpen(open);
          if (!open) refetch();
        }}
        mode="ingest"
      />
      {dialog}
    </section>
  );
}

type MemoryContentType = "fact" | "document";

interface UnifiedMemoryHit {
  type: MemoryContentType;
  id: string;
  title: string;
  snippet: string;
  score?: number;
}

/** Busca fatos e chunks RAG juntos no endpoint da Memory Workbench. */
function useMemoryContentSearch(workspaceId: string | undefined) {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<UnifiedMemoryHit[] | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    const trimmed = query.trim();
    if (!trimmed || !workspaceId) {
      setResults(null);
      return;
    }
    let alive = true;
    setLoading(true);
    const handle = setTimeout(() => {
      void (async () => {
        try {
          const params = new URLSearchParams({ q: trimmed });
          const res = await fetch(
            `/workspaces/${encodeURIComponent(workspaceId)}/memory/search?${params.toString()}`,
          );
          if (!res.ok || !alive) return;
          const data = (await res.json()) as { hits?: UnifiedMemoryHit[] };
          if (alive) setResults(Array.isArray(data.hits) ? data.hits : []);
        } catch {
          if (alive) setResults([]);
        } finally {
          if (alive) setLoading(false);
        }
      })();
    }, 300);
    return () => {
      alive = false;
      clearTimeout(handle);
    };
  }, [query, workspaceId]);

  return { query, setQuery, results, loading };
}

interface MemoryTabProps {
  threadId: string;
}

interface MemoryItem {
  id: string;
  kind: "fact" | "rag" | "web";
  title: string;
  subtitle?: string;
  content: string;
}

const WEB_TOOLS = new Set(["web_search", "fetch_url", "web_fetch"]);

function toText(value: unknown): string {
  if (typeof value === "string") return value;
  if (value == null) return "";
  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
}

/** Último segmento de um caminho (Windows ou POSIX). */
function baseName(path: string): string {
  const parts = path.split(/[/\\]/).filter(Boolean);
  return parts[parts.length - 1] || path;
}

function MemoryPill({ item }: { item: MemoryItem }) {
  const [open, setOpen] = useState(false);
  const Icon =
    item.kind === "fact" ? Brain : item.kind === "rag" ? Database : Globe;
  return (
    <div className="rounded-lg border border-border/60 bg-card/30">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-2 px-2.5 py-2 text-left"
        aria-expanded={open}
      >
        <ChevronRight
          className={`h-3.5 w-3.5 shrink-0 text-muted-foreground transition-transform ${open ? "rotate-90" : ""}`}
        />
        <Icon className="h-3.5 w-3.5 shrink-0 text-primary" />
        <span className="min-w-0 flex-1 truncate text-xs font-medium text-foreground">
          {item.title}
        </span>
        {item.subtitle && (
          <span className="shrink-0 truncate text-[10px] text-muted-foreground">
            {item.subtitle}
          </span>
        )}
      </button>
      {open && (
        <div className="max-h-80 overflow-auto border-t border-border/60 px-3 py-2">
          <MarkdownView content={item.content} />
        </div>
      )}
    </div>
  );
}

function MemorySearchBox({
  query,
  onChange,
}: {
  query: string;
  onChange: (value: string) => void;
}) {
  return (
    <div className="relative min-w-0 flex-1">
      <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted-foreground" />
      <input
        type="text"
        value={query}
        onChange={(e) => onChange(e.target.value)}
        placeholder={m.workbench_memory_search_placeholder()}
        className="w-full rounded-lg border border-border/60 bg-card/30 py-1.5 pl-7 pr-2.5 text-xs text-foreground placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-primary/50"
      />
    </div>
  );
}

export function MemoryTab({ threadId }: MemoryTabProps) {
  const [messages] = useThreadMessages(threadId);
  const activeWorkspaceId = useWorkspacesStore((s) => s.getActive()?.id);
  const jobs = useRagJobsStore((s) => s.jobs);
  const retryJob = useRagJobsStore((s) => s.retry);
  const loadJobs = useRagJobsStore((s) => s.load);
  const search = useMemoryContentSearch(activeWorkspaceId);
  const ragSettings = useRagSettings();
  const [memoryCount, setMemoryCount] = useState(0);
  const [memoryLoaded, setMemoryLoaded] = useState(false);
  const [bucketCount, setBucketCount] = useState(0);
  const [bucketsLoaded, setBucketsLoaded] = useState(false);

  const onMemoryContentChange = useCallback(
    (count: number, loaded: boolean) => {
      setMemoryCount(count);
      setMemoryLoaded(loaded);
    },
    [],
  );
  const onBucketContentChange = useCallback(
    (count: number, loaded: boolean) => {
      setBucketCount(count);
      setBucketsLoaded(loaded);
    },
    [],
  );

  useEffect(() => {
    if (activeWorkspaceId) void loadJobs(activeWorkspaceId);
  }, [activeWorkspaceId, loadJobs]);

  const ragJobs = useMemo(
    () =>
      Object.values(jobs).filter(
        (job) =>
          Boolean(activeWorkspaceId) && job.workspaceId === activeWorkspaceId,
      ),
    [jobs, activeWorkspaceId],
  );

  const { rag, web, activeWeb } = useMemo(() => {
    const ragItems: MemoryItem[] = [];
    const webItems: MemoryItem[] = [];
    const activeWebItems: string[] = [];
    const seenRag = new Set<string>();

    for (const msg of messages) {
      for (const citation of msg.ragCitations ?? []) {
        const key = `${citation.source}::${citation.chunk.slice(0, 64)}`;
        if (seenRag.has(key)) continue;
        seenRag.add(key);
        ragItems.push({
          id: `rag-${ragItems.length}`,
          kind: "rag",
          title: citation.source,
          subtitle: `[${citation.index}]`,
          content: citation.chunk,
        });
      }
      for (const call of msg.toolCalls ?? []) {
        if (!WEB_TOOLS.has(call.name)) continue;
        const args = call.args ?? {};
        const title =
          (typeof args.query === "string" && args.query) ||
          (typeof args.url === "string" && args.url) ||
          call.name;
        if (call.output == null || call.output === "") {
          activeWebItems.push(title);
          continue;
        }
        webItems.push({
          id: `web-${call.id}`,
          kind: "web",
          title,
          subtitle: call.name === "fetch_url" ? "fetch" : "search",
          content: toText(call.output) || m.workbench_memory_no_result(),
        });
      }
    }
    return { rag: ragItems, web: webItems, activeWeb: activeWebItems };
  }, [messages]);

  const hasActivity = ragJobs.length > 0 || activeWeb.length > 0;
  const hasSessionContext = hasActivity || rag.length > 0 || web.length > 0;
  const persistedContentLoaded = memoryLoaded && bucketsLoaded;
  const hasPersistedContent = memoryCount > 0 || bucketCount > 0;
  const showEmptyState =
    persistedContentLoaded &&
    !hasPersistedContent &&
    !hasSessionContext &&
    !search.query.trim();

  const searchSection = search.query.trim() && (
    <section className="space-y-1.5">
      <h3 className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
        <Search className="h-3 w-3" />
        {m.workbench_memory_search_results()}
        {search.results && ` (${search.results.length})`}
      </h3>
      {search.loading && (
        <div className="flex items-center gap-2 px-2.5 py-2 text-xs text-muted-foreground">
          <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin" />
          {m.workbench_memory_searching()}
        </div>
      )}
      {!search.loading && search.results?.length === 0 && (
        <p className="px-2.5 py-2 text-xs text-muted-foreground">
          {m.workbench_memory_search_no_results()}
        </p>
      )}
      {!search.loading &&
        search.results?.map((hit) => (
          <MemoryPill
            key={`${hit.type}-${hit.id}`}
            item={{
              id: `${hit.type}-${hit.id}`,
              kind: hit.type === "fact" ? "fact" : "rag",
              title: hit.title,
              subtitle:
                hit.type === "fact"
                  ? m.workbench_memory_type_fact()
                  : m.workbench_memory_type_document(),
              content: hit.snippet,
            }}
          />
        ))}
    </section>
  );

  return (
    <div className="flex h-full flex-col">
      <div className="flex shrink-0 items-center gap-2 px-3 pt-3">
        <MemorySearchBox query={search.query} onChange={search.setQuery} />
        <RagSettingsButton
          open={ragSettings.open}
          onToggle={ragSettings.toggle}
        />
      </div>
      <WorkbenchSettingsSurface
        descriptor={memorySettings}
        context={{ threadId, workspaceId: activeWorkspaceId ?? null }}
        open={ragSettings.open}
        onOpenChange={(open) =>
          open ? ragSettings.toggle() : ragSettings.close()
        }
        testId="rag-settings-panel"
      />
      <div className="flex-1 space-y-4 overflow-auto px-3 pb-3 pt-3">
        <WorkbenchSection
          icon={<Brain />}
          title={m.workbench_memory_content_title()}
          testId="saved-memory-content"
        >
          <BucketsPanel onContentChange={onBucketContentChange} />
          <MemoriesPanel
            compact
            hideEmpty
            onContentChange={onMemoryContentChange}
          />
          {showEmptyState && (
            <WorkbenchEmpty
              compact
              icon={<Brain className="mx-auto h-5 w-5" />}
            >
              {m.workbench_memory_content_empty()}
            </WorkbenchEmpty>
          )}
        </WorkbenchSection>

        {searchSection}
        {hasActivity && (
          <section className="space-y-1.5">
            <h3 className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
              {m.workbench_memory_activity()}
            </h3>
            {ragJobs.map((job) => {
              const pct =
                job.total > 0
                  ? Math.min(100, Math.round((job.processed / job.total) * 100))
                  : job.status === "done"
                    ? 100
                    : 5;
              const stalled =
                job.status === "paused" ||
                job.status === "failed" ||
                job.status === "unknown";
              return (
                <div
                  key={job.jobId}
                  className="rounded-lg border border-border/60 bg-card/30 px-2.5 py-2"
                >
                  <div className="flex items-center gap-2">
                    {job.status === "done" ? (
                      <Database className="h-3.5 w-3.5 shrink-0 text-emerald-500" />
                    ) : stalled ? (
                      <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-500" />
                    ) : (
                      <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-primary" />
                    )}
                    <span className="min-w-0 flex-1 truncate text-xs text-foreground">
                      {m.workbench_memory_indexing()} {baseName(job.path)}
                    </span>
                    <span className="shrink-0 text-[10px] tabular-nums text-muted-foreground">
                      {job.processed}/{job.total}
                    </span>
                  </div>
                  {stalled && job.errorReason ? (
                    <p className="mt-1.5 text-[11px] leading-snug text-amber-600 dark:text-amber-400">
                      {job.errorReason}
                    </p>
                  ) : (
                    <div className="mt-1.5 h-1 overflow-hidden rounded-full bg-muted/60">
                      <div
                        className="h-full bg-primary transition-all duration-300"
                        style={{ width: `${pct}%` }}
                      />
                    </div>
                  )}
                  {(job.status === "paused" || job.status === "failed") &&
                    job.failed > 0 && (
                      <button
                        type="button"
                        disabled={job.retrying}
                        onClick={() => void retryJob(job.jobId)}
                        className="mt-1.5 rounded border border-border/60 px-2 py-1 text-xs text-foreground disabled:opacity-50"
                      >
                        {job.retrying
                          ? m.error_banner_retrying()
                          : m.error_banner_retry()}
                      </button>
                    )}
                  {job.retryError && (
                    <p role="alert" className="mt-1 text-xs text-destructive">
                      {m.workbench_memory_retry_failed()}
                    </p>
                  )}
                </div>
              );
            })}
            {activeWeb.map((query, index) => (
              <div
                key={`active-web-${index}`}
                className="flex items-center gap-2 rounded-lg border border-border/60 bg-card/30 px-2.5 py-2"
              >
                <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-primary" />
                <span className="min-w-0 flex-1 truncate text-xs text-foreground">
                  {m.workbench_memory_searching()} {query}
                </span>
              </div>
            ))}
          </section>
        )}

        {rag.length > 0 && (
          <section className="space-y-1.5">
            <h3 className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
              <Database className="h-3 w-3" />
              {m.workbench_memory_group_rag()} ({rag.length})
            </h3>
            {rag.map((item) => (
              <MemoryPill key={item.id} item={item} />
            ))}
          </section>
        )}
        {web.length > 0 && (
          <section className="space-y-1.5">
            <h3 className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-muted-foreground">
              <Globe className="h-3 w-3" />
              {m.workbench_memory_group_web()} ({web.length})
            </h3>
            {web.map((item) => (
              <MemoryPill key={item.id} item={item} />
            ))}
          </section>
        )}
      </div>
    </div>
  );
}
