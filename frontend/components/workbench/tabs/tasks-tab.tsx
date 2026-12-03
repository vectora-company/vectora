"use client";

/**
 * Workbench "Tarefas" — rotinas/webhooks em segundo plano da sessão atual.
 *
 * Lista as tarefas em segundo plano da sessão (toggle, rodar agora, remover),
 * um formulário de criação e o log de execuções com link para a thread-resultado.
 * Atualiza ao vivo via SSE de webhooks (eventos `background_run.*`).
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "@tanstack/react-router";
import {
  ChevronRight,
  Loader2,
  Plus,
  Play,
  Trash2,
  ExternalLink,
  ListTodo,
  Pencil,
} from "lucide-react";

import {
  useBackgroundTasks,
  type BackgroundKind,
  type BackgroundTask,
  type CreateTaskInput,
  type TriggerType,
} from "@/lib/hooks/use-background-tasks";
import { useWebhookEvents } from "@/lib/hooks/use-webhook-events";
import { useWorkspacesStore } from "@/lib/stores/workspaces-store";
import { Switch } from "@/components/ui/switch";
import { WorkbenchDialog } from "@/components/workbench/workbench-dialog";
import { m } from "@/lib/paraglide/messages";
import {
  WorkbenchEmpty,
  WorkbenchLoading,
  WorkbenchToolbar,
} from "../primitives";
import { notificationKey, notifyOnce } from "@/lib/notifications/notify-once";
import { useSettingsStore } from "@/lib/stores/settings-store";
import { useToastStore } from "@/lib/stores/toast-store";

interface DraftState {
  kind: BackgroundKind;
  name: string;
  instruction: string;
  trigger_type: TriggerType;
  cron_expr: string;
  schedule_mode:
    "daily" | "weekdays" | "weekly" | "monthly" | "interval" | "custom";
  time: string;
  weekdays: number[];
  day_of_month: number;
  interval_value: number;
  interval_unit: "hours" | "minutes";
  provider: string;
  events: string;
  agent_profile_id: string;
}

interface AgentProfileOption {
  id: string;
  name: string;
  model_override: string | null;
}

const EMPTY_DRAFT: DraftState = {
  kind: "routine",
  name: "",
  instruction: "",
  trigger_type: "interval",
  cron_expr: "0 9 * * *",
  schedule_mode: "daily",
  time: "09:00",
  weekdays: [1],
  day_of_month: 1,
  interval_value: 2,
  interval_unit: "hours",
  provider: "github",
  events: "push",
  agent_profile_id: "",
};

function statusLabel(status: string): string {
  if (status === "done") return m.background_status_done();
  if (status === "error") return m.background_status_error();
  if (status === "awaiting_approval") return m.background_status_awaiting();
  if (status === "cancelled") return m.background_status_cancelled();
  return m.background_status_running();
}

function formatNextRun(value: string, timeZone: string | null): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  try {
    return new Intl.DateTimeFormat(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
      ...(timeZone ? { timeZone } : {}),
    }).format(date);
  } catch {
    return date.toISOString();
  }
}

function scheduleToCron(draft: DraftState): string {
  if (draft.schedule_mode === "custom") return draft.cron_expr.trim();
  if (draft.schedule_mode === "interval") {
    const max = draft.interval_unit === "hours" ? 23 : 59;
    const value = Math.min(max, Math.max(1, Math.floor(draft.interval_value)));
    return draft.interval_unit === "minutes"
      ? `*/${value} * * * *`
      : `0 */${value} * * *`;
  }

  const [hourText, minuteText] = draft.time.split(":");
  const hour = Math.min(23, Math.max(0, Number(hourText) || 0));
  const minute = Math.min(59, Math.max(0, Number(minuteText) || 0));
  const days =
    draft.schedule_mode === "weekdays"
      ? "1-5"
      : draft.schedule_mode === "weekly"
        ? draft.weekdays.toSorted((a, b) => a - b).join(",") || "1"
        : "*";
  if (draft.schedule_mode === "monthly") {
    return `${minute} ${hour} ${Math.min(28, Math.max(1, draft.day_of_month))} * *`;
  }
  return `${minute} ${hour} * * ${days}`;
}

function isValidCron(expression: string): boolean {
  const fields = expression.trim().split(/\s+/);
  if (fields.length !== 5) return false;
  const ranges = [
    [0, 59],
    [0, 23],
    [1, 31],
    [1, 12],
    [0, 7],
  ] as const;
  return fields.every((field, index) => {
    if (!field) return false;
    return field.split(",").every((part) => {
      const match = /^(\*|\d+)(?:-(\d+))?(?:\/(\d+))?$/.exec(part);
      if (!match) return false;
      const [, startText, endText, stepText] = match;
      if (stepText && Number(stepText) < 1) return false;
      const [min, max] = ranges[index]!;
      if (startText === "*") return endText === undefined;
      const start = Number(startText);
      const end = endText === undefined ? start : Number(endText);
      return start >= min && end <= max && start <= end;
    });
  });
}

function draftFromTask(task: BackgroundTask): DraftState {
  const cron =
    typeof task.trigger_config.cron_expr === "string"
      ? task.trigger_config.cron_expr
      : "0 9 * * *";
  const fields = cron.trim().split(/\s+/);
  const draft: DraftState = {
    ...EMPTY_DRAFT,
    kind: task.kind,
    name: task.name,
    instruction: task.instruction,
    trigger_type: task.trigger_type,
    cron_expr: cron,
    provider:
      typeof task.trigger_config.provider === "string"
        ? task.trigger_config.provider
        : "github",
    events: Array.isArray(task.trigger_config.events)
      ? task.trigger_config.events.join(", ")
      : "push",
    agent_profile_id: task.agent_profile_id ?? "",
  };

  if (task.trigger_type !== "interval" || fields.length !== 5) return draft;
  const [minute, hour, , , day] = fields;
  if (minute?.startsWith("*/")) {
    const interval = Number(minute.slice(2));
    if (![1, 2, 3, 4, 5, 6, 10, 12, 15, 20, 30].includes(interval)) {
      return { ...draft, schedule_mode: "custom" };
    }
    return {
      ...draft,
      schedule_mode: "interval",
      interval_value: interval,
      interval_unit: "minutes",
    };
  }
  if (hour?.startsWith("*/")) {
    const interval = Number(hour.slice(2));
    if (![1, 2, 3, 4, 6, 8, 12].includes(interval)) {
      return { ...draft, schedule_mode: "custom" };
    }
    return {
      ...draft,
      schedule_mode: "interval",
      interval_value: interval,
      interval_unit: "hours",
    };
  }
  if (day === "1-5" && fields[2] === "*" && fields[3] === "*") {
    return { ...draft, schedule_mode: "weekdays" };
  }
  if (
    /^\d+$/.test(minute ?? "") &&
    /^\d+$/.test(hour ?? "") &&
    /^\d+$/.test(fields[2] ?? "") &&
    fields[3] === "*" &&
    day === "*"
  ) {
    const dayOfMonth = Number(fields[2]);
    if (dayOfMonth >= 1 && dayOfMonth <= 28) {
      return { ...draft, schedule_mode: "monthly", day_of_month: dayOfMonth };
    }
  }
  if (day && day !== "*" && fields[2] === "*" && fields[3] === "*") {
    const weekdays = day
      .split(",")
      .map(Number)
      .filter((value) => Number.isInteger(value) && value >= 0 && value <= 6);
    if (weekdays.length === day.split(",").length && weekdays.length > 0) {
      return {
        ...draft,
        schedule_mode: "weekly",
        weekdays,
      };
    }
  }
  if (
    day === "*" &&
    fields[2] === "*" &&
    fields[3] === "*" &&
    /^\d+$/.test(minute ?? "") &&
    /^\d+$/.test(hour ?? "")
  ) {
    const parsedHour = Number(hour);
    const parsedMinute = Number(minute);
    if (parsedHour <= 23 && parsedMinute <= 59) {
      return {
        ...draft,
        schedule_mode: "daily",
        time: `${String(parsedHour).padStart(2, "0")}:${String(parsedMinute).padStart(2, "0")}`,
      };
    }
  }
  return { ...draft, schedule_mode: "custom" };
}

interface BackgroundRun {
  id: string;
  task_id: string;
  run_thread_id: string | null;
  trigger_source: string;
  status: string;
  summary: string | null;
  started_at: string;
  finished_at: string | null;
}

/** Card de execução — colapsado por padrão (título curto, quebra em
 * múltiplas linhas nunca overflow horizontal); clicar expande revelando o
 * `summary` completo. Botões de ação (aprovar/rejeitar/cancelar/abrir
 * thread) ficam sempre visíveis no cabeçalho, independente do estado de
 * expansão — nunca escondidos atrás de um clique extra. */
function RunItem({
  run,
  onResolve,
  onOpenThread,
}: {
  run: BackgroundRun;
  onResolve: (decision: "approve" | "reject" | "cancel") => void;
  onOpenThread: () => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const hasDetail = Boolean(run.summary?.trim());

  return (
    <li className="border border-border/40 rounded overflow-hidden">
      <div className="flex items-center justify-between gap-2 px-2 py-1">
        <button
          type="button"
          onClick={() => hasDetail && setExpanded((v) => !v)}
          aria-expanded={expanded}
          disabled={!hasDetail}
          className="flex min-w-0 flex-1 items-center gap-1 text-left disabled:cursor-default"
        >
          {hasDetail && (
            <ChevronRight
              className={`w-3 h-3 shrink-0 text-muted-foreground transition-transform ${
                expanded ? "rotate-90" : ""
              }`}
            />
          )}
          <span
            className={`shrink-0 ${
              run.status === "error"
                ? "text-destructive"
                : run.status === "done"
                  ? "text-emerald-500"
                  : "text-amber-500"
            }`}
          >
            {statusLabel(run.status)}
          </span>
          <span className="min-w-0 flex-1 break-words text-muted-foreground line-clamp-1">
            {run.summary ?? ""}
          </span>
        </button>
        <div className="flex items-center gap-1 shrink-0">
          {run.status === "awaiting_approval" && (
            <>
              <button
                onClick={() => onResolve("approve")}
                className="px-1.5 py-0.5 text-[10px] rounded bg-emerald-500/15 text-emerald-600 dark:text-emerald-400 hover:bg-emerald-500/25"
              >
                {m.background_approve()}
              </button>
              <button
                onClick={() => onResolve("reject")}
                className="px-1.5 py-0.5 text-[10px] rounded bg-muted hover:bg-muted/70"
              >
                {m.background_reject()}
              </button>
              <button
                onClick={() => onResolve("cancel")}
                className="px-1.5 py-0.5 text-[10px] rounded bg-destructive/15 text-destructive hover:bg-destructive/25"
              >
                {m.background_cancel_run()}
              </button>
            </>
          )}
          {run.run_thread_id && (
            <button
              onClick={onOpenThread}
              title={m.background_open_thread()}
              className="p-1 text-muted-foreground hover:text-foreground"
            >
              <ExternalLink className="w-3 h-3" />
            </button>
          )}
        </div>
      </div>
      {expanded && hasDetail && (
        <pre className="mx-2 mb-2 max-h-48 overflow-auto whitespace-pre-wrap break-words rounded bg-muted/30 p-2 text-[10px] text-muted-foreground">
          {run.summary}
        </pre>
      )}
    </li>
  );
}

/** Resolve uma run pausada em HITL (approve/reject/cancel) via o endpoint. */
async function resolveRun(
  threadId: string,
  runId: string,
  decision: "approve" | "reject" | "cancel",
): Promise<void> {
  await fetch(
    `/sessions/${encodeURIComponent(threadId)}/background/runs/${encodeURIComponent(
      runId,
    )}/resume`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision }),
    },
  );
}

export function TasksTab({ threadId }: { threadId: string }) {
  const navigate = useNavigate();
  const workspace = useWorkspacesStore((s) => s.getActive());
  const taskNotifications = useSettingsStore((s) => s.taskNotifications);
  const {
    tasks,
    runs,
    loading,
    refetch,
    createTask,
    updateTask,
    toggleTask,
    deleteTask,
    runTask,
  } = useBackgroundTasks(threadId);

  const [showForm, setShowForm] = useState(false);
  const [editingTaskId, setEditingTaskId] = useState<string | null>(null);
  const [draft, setDraft] = useState<DraftState>(EMPTY_DRAFT);
  const [submitting, setSubmitting] = useState(false);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [agentProfiles, setAgentProfiles] = useState<AgentProfileOption[]>([]);
  const [userTimezone, setUserTimezone] = useState<string | null>(null);
  const cronValid =
    draft.trigger_type !== "interval" ||
    draft.schedule_mode !== "custom" ||
    isValidCron(draft.cron_expr);

  useEffect(() => {
    void fetch("/admin/timezone", { credentials: "include" })
      .then((response) => (response.ok ? response.json() : null))
      .then((data: unknown) => {
        if (
          typeof data === "object" &&
          data !== null &&
          "timezone" in data &&
          typeof data.timezone === "string" &&
          data.timezone
        ) {
          setUserTimezone(data.timezone);
        }
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!showForm) return;
    void fetch("/agent-profiles", { credentials: "include" })
      .then((response) => (response.ok ? response.json() : []))
      .then((data: unknown) => {
        const profiles = Array.isArray(data)
          ? data.filter(
              (item): item is AgentProfileOption =>
                typeof item === "object" &&
                item !== null &&
                "id" in item &&
                typeof item.id === "string" &&
                "name" in item &&
                typeof item.name === "string" &&
                "model_override" in item &&
                (typeof item.model_override === "string" ||
                  item.model_override === null),
            )
          : [];
        setAgentProfiles(profiles);
      })
      .catch(() => setAgentProfiles([]));
  }, [showForm]);

  // Revalida ao receber um evento de run em segundo plano via SSE.
  const onWebhook = useCallback(
    (evt: {
      provider: string;
      event_type?: string;
      data?: Record<string, unknown>;
    }) => {
      if (evt.provider !== "background") return;
      void refetch();
      if (!taskNotifications) return;
      const showToast = () => {
        useToastStore.getState().info(m.background_tasks_title());
        return true;
      };
      // Reconexão do canal de eventos pode reentregar o mesmo evento: a chave
      // liga o aviso à thread, à run e ao estado, e cada um aparece uma vez.
      // Sem `run_id` não há como identificar a repetição, então avisa.
      const runId = typeof evt.data?.run_id === "string" ? evt.data.run_id : "";
      if (!runId) {
        showToast();
        return;
      }
      notifyOnce(
        notificationKey(threadId, runId, evt.event_type ?? "background"),
        showToast,
      );
    },
    [refetch, taskNotifications, threadId],
  );
  useWebhookEvents(onWebhook);

  const handleCreate = async () => {
    if (!draft.name.trim() || !draft.instruction.trim()) return;
    setSubmitting(true);
    try {
      const trigger_config: Record<string, unknown> =
        draft.trigger_type === "interval"
          ? { cron_expr: scheduleToCron(draft) }
          : draft.trigger_type === "webhook"
            ? {
                provider: draft.provider.trim(),
                events: draft.events
                  .split(",")
                  .map((e) => e.trim())
                  .filter(Boolean),
              }
            : {};
      const input: CreateTaskInput = {
        kind: draft.kind,
        name: draft.name.trim(),
        instruction: draft.instruction.trim(),
        trigger_type: draft.trigger_type,
        trigger_config,
        workspace_id: workspace?.id ?? null,
        agent_profile_id: draft.agent_profile_id || null,
      };
      const ok = editingTaskId
        ? await updateTask(editingTaskId, {
            name: input.name,
            instruction: input.instruction,
            trigger_config: input.trigger_config,
            agent_profile_id: input.agent_profile_id,
          })
        : await createTask(input);
      if (ok) {
        setDraft(EMPTY_DRAFT);
        setEditingTaskId(null);
        setShowForm(false);
      }
    } finally {
      setSubmitting(false);
    }
  };

  const openCreate = () => {
    setDraft(EMPTY_DRAFT);
    setEditingTaskId(null);
    setShowAdvanced(false);
    setShowForm(true);
  };

  const closeForm = () => {
    setShowForm(false);
    setEditingTaskId(null);
    setDraft(EMPTY_DRAFT);
    setShowAdvanced(false);
  };

  const openEdit = (task: BackgroundTask) => {
    setDraft(draftFromTask(task));
    setEditingTaskId(task.id);
    setShowForm(true);
  };

  const runsByTask = useMemo(() => {
    const map = new Map<string, number>();
    for (const r of runs) map.set(r.task_id, (map.get(r.task_id) ?? 0) + 1);
    return map;
  }, [runs]);

  if (loading) {
    return <WorkbenchLoading />;
  }

  const allEmpty = tasks.length === 0 && runs.length === 0;

  return (
    <div className="relative flex h-full flex-col text-xs">
      <WorkbenchToolbar>
        <button
          onClick={openCreate}
          className="flex items-center gap-1.5 text-xs px-2.5 py-1 rounded bg-primary text-primary-foreground hover:bg-primary/90 transition-colors"
          data-testid="background-new-task"
        >
          <Plus className="w-3 h-3" />
          {m.background_new_task()}
        </button>
      </WorkbenchToolbar>

      <WorkbenchDialog
        open={showForm}
        onOpenChange={(open) => (open ? setShowForm(true) : closeForm())}
        title={
          editingTaskId ? m.background_edit_task() : m.background_new_task()
        }
        testId="tasks-form-panel"
        resizable={false}
        defaultWidth={680}
        defaultHeight={440}
        bodyMode="content"
      >
        <div className="min-w-0 space-y-3 p-4">
          <input
            value={draft.name}
            onChange={(e) => setDraft({ ...draft, name: e.target.value })}
            placeholder={m.background_field_name()}
            className="h-9 w-full rounded border border-border/60 bg-background px-3"
            aria-label={m.background_field_name()}
          />
          <textarea
            value={draft.instruction}
            onChange={(e) =>
              setDraft({ ...draft, instruction: e.target.value })
            }
            placeholder={m.background_field_instruction()}
            rows={3}
            className="min-h-20 max-h-40 w-full resize-y rounded border border-border/60 bg-background px-3 py-2"
            aria-label={m.background_field_instruction()}
          />
          <section className="overflow-hidden rounded-lg border border-border/50">
            <label className="flex items-center justify-between gap-3 px-3 py-3">
              <span className="text-sm font-medium">
                {m.background_repeat()}
              </span>
              <select
                value={
                  draft.trigger_type === "interval"
                    ? draft.schedule_mode
                    : draft.trigger_type
                }
                disabled={editingTaskId !== null}
                onChange={(e) => {
                  const value = e.target.value;
                  if (value === "webhook" || value === "manual") {
                    setDraft({
                      ...draft,
                      trigger_type: value,
                      kind: value === "webhook" ? "heartbreak" : "routine",
                    });
                    return;
                  }
                  setDraft({
                    ...draft,
                    trigger_type: "interval",
                    schedule_mode: value as DraftState["schedule_mode"],
                  });
                }}
                className="max-w-52 bg-transparent text-right text-sm outline-none"
                aria-label={m.background_repeat()}
              >
                <option value="daily">{m.background_repeat_daily()}</option>
                <option value="weekdays">
                  {m.background_repeat_weekdays()}
                </option>
                <option value="weekly">{m.background_repeat_weekly()}</option>
                <option value="monthly">{m.background_repeat_monthly()}</option>
                <option value="interval">
                  {m.background_repeat_interval()}
                </option>
                {showAdvanced && (
                  <option value="custom">{m.background_repeat_custom()}</option>
                )}
                <option value="manual">{m.background_trigger_manual()}</option>
                <option value="webhook">
                  {m.background_trigger_webhook()}
                </option>
              </select>
            </label>
            {draft.trigger_type === "interval" &&
              draft.schedule_mode !== "interval" &&
              draft.schedule_mode !== "custom" && (
                <div className="grid grid-cols-[1fr_auto] items-center gap-3 border-t border-border/40 px-3 py-2">
                  <span className="text-sm">{m.background_time()}</span>
                  <input
                    type="time"
                    value={draft.time}
                    onChange={(e) =>
                      setDraft({ ...draft, time: e.target.value })
                    }
                    className="rounded border border-border/50 bg-background px-2 py-1.5 text-sm"
                    aria-label={m.background_time()}
                  />
                  {draft.schedule_mode === "weekly" && (
                    <fieldset className="col-span-2 space-y-2">
                      <legend className="text-sm">
                        {m.background_weekday()}
                      </legend>
                      <div className="flex flex-wrap gap-1.5">
                        {[
                          m.background_sunday(),
                          m.background_monday(),
                          m.background_tuesday(),
                          m.background_wednesday(),
                          m.background_thursday(),
                          m.background_friday(),
                          m.background_saturday(),
                        ].map((day, index) => {
                          const selected = draft.weekdays.includes(index);
                          return (
                            <button
                              key={day}
                              type="button"
                              aria-pressed={selected}
                              onClick={() => {
                                if (selected && draft.weekdays.length === 1)
                                  return;
                                setDraft({
                                  ...draft,
                                  weekdays: selected
                                    ? draft.weekdays.filter(
                                        (item) => item !== index,
                                      )
                                    : [...draft.weekdays, index],
                                });
                              }}
                              className={`rounded-full border px-2.5 py-1 text-xs ${selected ? "border-primary bg-primary/15 text-foreground" : "border-border/50 text-muted-foreground"}`}
                            >
                              {day}
                            </button>
                          );
                        })}
                      </div>
                    </fieldset>
                  )}
                  {draft.schedule_mode === "monthly" && (
                    <label className="col-span-2 grid grid-cols-[1fr_auto] items-center text-sm">
                      <span>{m.background_day_of_month()}</span>
                      <input
                        type="number"
                        min={1}
                        max={28}
                        value={draft.day_of_month}
                        onChange={(e) =>
                          setDraft({
                            ...draft,
                            day_of_month: Number(e.target.value),
                          })
                        }
                        aria-label={m.background_day_of_month()}
                        className="w-20 rounded border border-border/50 bg-background px-2 py-1.5"
                      />
                    </label>
                  )}
                  <p className="col-span-2 text-xs text-muted-foreground">
                    {m.background_timezone_hint()}
                  </p>
                </div>
              )}
            {draft.trigger_type === "interval" &&
              draft.schedule_mode === "interval" && (
                <div className="grid grid-cols-[1fr_auto_auto] items-center gap-2 border-t border-border/40 px-3 py-2">
                  <span className="text-sm">
                    {m.background_repeat_interval()}
                  </span>
                  <select
                    value={draft.interval_value}
                    onChange={(e) =>
                      setDraft({
                        ...draft,
                        interval_value: Number(e.target.value),
                      })
                    }
                    className="w-20 rounded border border-border/50 bg-background px-2 py-1.5 text-sm"
                    aria-label={m.background_interval_value()}
                  >
                    {(draft.interval_unit === "hours"
                      ? [1, 2, 3, 4, 6, 8, 12]
                      : [1, 2, 3, 4, 5, 6, 10, 12, 15, 20, 30]
                    ).map((value) => (
                      <option key={value} value={value}>
                        {value}
                      </option>
                    ))}
                  </select>
                  <select
                    value={draft.interval_unit}
                    onChange={(e) =>
                      setDraft({
                        ...draft,
                        interval_unit: e.target
                          .value as DraftState["interval_unit"],
                      })
                    }
                    className="rounded border border-border/50 bg-background px-2 py-1.5 text-sm"
                    aria-label={m.background_interval_unit()}
                  >
                    <option value="hours">{m.background_hours()}</option>
                    <option value="minutes">{m.background_minutes()}</option>
                  </select>
                </div>
              )}
            {draft.trigger_type === "interval" &&
              draft.schedule_mode === "custom" && (
                <input
                  value={draft.cron_expr}
                  onChange={(e) =>
                    setDraft({ ...draft, cron_expr: e.target.value })
                  }
                  placeholder={m.background_field_cron()}
                  aria-label={m.background_field_cron()}
                  className="m-3 w-[calc(100%-1.5rem)] rounded border border-border/60 bg-background px-2 py-2 font-mono"
                />
              )}
            {draft.trigger_type === "webhook" && (
              <div className="grid grid-cols-2 gap-2 border-t border-border/40 p-3">
                <input
                  value={draft.provider}
                  onChange={(e) =>
                    setDraft({ ...draft, provider: e.target.value })
                  }
                  placeholder={m.background_field_provider()}
                  aria-label={m.background_field_provider()}
                  className="min-w-0 rounded border border-border/60 bg-background px-2 py-2"
                />
                <input
                  value={draft.events}
                  onChange={(e) =>
                    setDraft({ ...draft, events: e.target.value })
                  }
                  placeholder={m.background_field_events()}
                  aria-label={m.background_field_events()}
                  className="min-w-0 rounded border border-border/60 bg-background px-2 py-2"
                />
              </div>
            )}
          </section>
          <div className="flex items-center justify-between">
            <button
              type="button"
              onClick={() => setShowAdvanced((value) => !value)}
              aria-expanded={showAdvanced}
              className="text-sm text-muted-foreground hover:text-foreground"
            >
              {m.background_advanced()}
            </button>
            {showAdvanced && (
              <div className="grid gap-2 sm:grid-cols-2">
                <label className="flex min-w-0 items-center justify-between gap-2 text-sm">
                  <span>{m.background_kind()}</span>
                  <select
                    disabled={editingTaskId !== null}
                    value={draft.kind}
                    onChange={(e) =>
                      setDraft({
                        ...draft,
                        kind: e.target.value as BackgroundKind,
                      })
                    }
                    className="min-w-0 rounded border border-border/50 bg-background px-2 py-1.5 disabled:opacity-60"
                  >
                    <option value="routine">
                      {m.background_kind_routine()}
                    </option>
                    <option value="heartbreak">
                      {m.background_kind_heartbreak()}
                    </option>
                  </select>
                </label>
                <label className="flex min-w-0 items-center justify-between gap-2 text-sm">
                  <span>{m.background_agent_profile()}</span>
                  <select
                    value={draft.agent_profile_id}
                    onChange={(e) =>
                      setDraft({ ...draft, agent_profile_id: e.target.value })
                    }
                    className="min-w-0 max-w-48 rounded border border-border/50 bg-background px-2 py-1.5"
                    aria-label={m.background_agent_profile()}
                  >
                    <option value="">{m.background_agent_default()}</option>
                    {agentProfiles.map((profile) => (
                      <option key={profile.id} value={profile.id}>
                        {profile.name}
                        {profile.model_override
                          ? ` · ${profile.model_override}`
                          : ""}
                      </option>
                    ))}
                  </select>
                </label>
              </div>
            )}
          </div>
          {draft.trigger_type === "interval" &&
            draft.schedule_mode === "custom" &&
            !cronValid && (
              <p role="alert" className="text-xs text-destructive">
                {m.background_cron_invalid()}
              </p>
            )}
        </div>
        <div className="flex justify-end gap-2 border-t border-border/40 px-4 py-3">
          <button
            onClick={closeForm}
            className="rounded px-3 py-1.5 text-muted-foreground hover:bg-muted/50"
          >
            {m.background_cancel()}
          </button>
          <button
            onClick={() => void handleCreate()}
            disabled={
              submitting ||
              !draft.name.trim() ||
              !draft.instruction.trim() ||
              !cronValid
            }
            className="rounded bg-primary px-3 py-1.5 text-primary-foreground disabled:opacity-50"
            data-testid="background-create"
          >
            {submitting ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : editingTaskId ? (
              m.background_save()
            ) : (
              m.background_create()
            )}
          </button>
        </div>
      </WorkbenchDialog>

      {allEmpty ? (
        <WorkbenchEmpty
          icon={<ListTodo className="w-6 h-6 text-muted-foreground/40" />}
        >
          {m.background_empty()}
        </WorkbenchEmpty>
      ) : (
        <div className="flex-1 overflow-y-auto min-h-0 px-3 pt-3 pb-3 space-y-4">
          {tasks.length === 0 ? null : (
            <ul className="space-y-2" data-testid="background-task-list">
              {tasks.map((t) => (
                <li
                  key={t.id}
                  className="border border-border/60 rounded-md p-2 space-y-1"
                  data-testid="background-task-item"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium truncate">{t.name}</span>
                    <div className="flex items-center gap-1 shrink-0">
                      {(t.kind === "routine" || t.kind === "heartbreak") &&
                        (t.trigger_type === "interval" ||
                          t.trigger_type === "webhook" ||
                          t.trigger_type === "manual") && (
                          <button
                            onClick={() => openEdit(t)}
                            title={m.background_edit_task()}
                            aria-label={m.background_edit_task()}
                            className="p-1 text-muted-foreground hover:text-foreground"
                            data-testid="background-edit"
                          >
                            <Pencil className="w-3 h-3" />
                          </button>
                        )}
                      {t.kind !== "subagent" && (
                        <button
                          onClick={() => void runTask(t.id)}
                          title={m.background_run_now()}
                          className="p-1 text-muted-foreground hover:text-foreground"
                          data-testid="background-run-now"
                        >
                          <Play className="w-3 h-3" />
                        </button>
                      )}
                      <button
                        onClick={() => void deleteTask(t.id)}
                        title={m.background_delete()}
                        className="p-1 text-muted-foreground hover:text-destructive"
                      >
                        <Trash2 className="w-3 h-3" />
                      </button>
                      {t.kind !== "subagent" && (
                        <Switch
                          checked={t.enabled}
                          onCheckedChange={(v) => void toggleTask(t.id, v)}
                          aria-label={
                            t.enabled
                              ? m.background_active()
                              : m.background_paused()
                          }
                        />
                      )}
                    </div>
                  </div>
                  <p className="text-muted-foreground truncate">
                    {t.instruction}
                  </p>
                  <div className="flex items-center gap-2 text-[10px] text-muted-foreground">
                    <span className="px-1 rounded bg-muted/60">
                      {t.kind === "routine"
                        ? m.background_kind_routine()
                        : t.kind === "heartbreak"
                          ? m.background_kind_heartbreak()
                          : m.background_trigger_subagent()}
                    </span>
                    <span className="px-1 rounded bg-muted/60">
                      {t.trigger_type === "interval"
                        ? m.background_trigger_interval()
                        : t.trigger_type === "webhook"
                          ? m.background_trigger_webhook()
                          : t.trigger_type === "subagent"
                            ? m.background_trigger_subagent()
                            : m.background_trigger_manual()}
                    </span>
                    <span>
                      {m.background_last_run()}:{" "}
                      {t.last_run_at ?? m.background_never()}
                    </span>
                    {t.next_run_at && (
                      <span>
                        {m.background_next_run()}:{" "}
                        {formatNextRun(t.next_run_at, userTimezone)}
                        {userTimezone ? ` (${userTimezone})` : ""}
                      </span>
                    )}
                    {runsByTask.has(t.id) && (
                      <span>· {runsByTask.get(t.id)}×</span>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}

          <div className="space-y-2 border-t border-border/40 pt-3">
            <span className="font-medium">{m.background_runs_title()}</span>
            {runs.length === 0 ? (
              <div className="flex flex-col items-center justify-center gap-1 py-4 text-center">
                <p className="text-muted-foreground">
                  {m.background_no_runs()}
                </p>
              </div>
            ) : (
              <ul className="space-y-1" data-testid="background-run-list">
                {runs.map((r) => (
                  <RunItem
                    key={r.id}
                    run={r}
                    onResolve={(decision) =>
                      void resolveRun(threadId, r.id, decision).then(() =>
                        refetch(),
                      )
                    }
                    onOpenThread={() =>
                      void navigate({
                        to: "/session/$threadId",
                        params: { threadId: r.run_thread_id as string },
                      })
                    }
                  />
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
