// @vitest-environment jsdom
/**
 * TasksTab — delegação de subagente (trigger_type/kind "subagent") aparece
 * com o badge próprio e sem os controles de rodar-agora/toggle, que não se
 * aplicam a uma tarefa-âncora auto-gerenciada pelo backend.
 */
import { describe, it, expect, vi, afterEach } from "vitest";
import {
  render,
  screen,
  cleanup,
  fireEvent,
  act,
} from "@testing-library/react";
import { TasksTab } from "../tasks-tab";
import { useToastStore } from "@/lib/stores/toast-store";

vi.mock("@tanstack/react-router", () => ({
  useNavigate: () => vi.fn(),
}));

vi.mock("@/lib/paraglide/messages", () => ({
  m: new Proxy(
    {},
    {
      get:
        (_t, prop) =>
        (...args: unknown[]) =>
          args.length
            ? `${String(prop)}(${JSON.stringify(args[0])})`
            : String(prop),
    },
  ),
}));

vi.mock("@/lib/stores/workspaces-store", () => ({
  useWorkspacesStore: (sel: (s: { getActive: () => undefined }) => unknown) =>
    sel({ getActive: () => undefined }),
}));

const webhook = vi.hoisted(() => ({
  handler: null as null | ((evt: unknown) => void),
}));
vi.mock("@/lib/hooks/use-webhook-events", () => ({
  useWebhookEvents: (handler: (evt: unknown) => void) => {
    webhook.handler = handler;
  },
}));

const mockTasks = vi.fn();
vi.mock("@/lib/hooks/use-background-tasks", async () => {
  const actual = await vi.importActual<
    typeof import("@/lib/hooks/use-background-tasks")
  >("@/lib/hooks/use-background-tasks");
  return {
    ...actual,
    useBackgroundTasks: () => mockTasks(),
  };
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});

function baseHook(overrides: Partial<ReturnType<typeof mockTasks>> = {}) {
  return {
    tasks: [],
    runs: [],
    loading: false,
    refetch: vi.fn(),
    createTask: vi.fn(),
    updateTask: vi.fn(),
    toggleTask: vi.fn(),
    deleteTask: vi.fn(),
    runTask: vi.fn(),
    ...overrides,
  };
}

function runsHook(summary: string, status = "done") {
  return baseHook({
    runs: [
      {
        id: "run-1",
        task_id: "t1",
        run_thread_id: "bg-t1-1",
        trigger_source: "manual",
        status,
        summary,
        started_at: "2025",
        finished_at: "2025",
      },
    ],
  });
}

describe("TasksTab", () => {
  it("abre o formulário em uma janela compacta sem persistir tamanho herdado", async () => {
    mockTasks.mockReturnValue(baseHook());
    render(<TasksTab threadId="t1" />);

    await act(async () =>
      fireEvent.click(screen.getByTestId("background-new-task")),
    );
    const dialog = screen.getByTestId("tasks-form-panel");
    expect(dialog.style.width).toContain("680px");
    expect(dialog.style.width).toContain("100vw");
    expect(dialog.style.height).toBe("auto");
    expect(dialog.style.maxHeight).toContain("100vh");
    expect(dialog).not.toHaveTextContent(
      "background_new_task\nbackground_new_task",
    );
  });

  it("mantém cron personalizado oculto até avançado e bloqueia expressão inválida", async () => {
    const createTask = vi.fn().mockResolvedValue(true);
    mockTasks.mockReturnValue(baseHook({ createTask }));
    render(<TasksTab threadId="thread-cron" />);
    fireEvent.click(screen.getByTestId("background-new-task"));
    fireEvent.change(screen.getByLabelText("background_field_name"), {
      target: { value: "Rotina cron" },
    });
    fireEvent.change(screen.getByLabelText("background_field_instruction"), {
      target: { value: "Executar" },
    });
    expect(
      screen.queryByRole("option", { name: "background_repeat_custom" }),
    ).not.toBeInTheDocument();
    await act(async () =>
      fireEvent.click(
        screen.getByRole("button", { name: "background_advanced" }),
      ),
    );
    fireEvent.change(screen.getByLabelText("background_repeat"), {
      target: { value: "custom" },
    });
    fireEvent.change(screen.getByLabelText("background_field_cron"), {
      target: { value: "99 99 * * *" },
    });
    expect(screen.getByRole("alert")).toHaveTextContent(
      "background_cron_invalid",
    );
    expect(screen.getByTestId("background-create")).toBeDisabled();
    expect(createTask).not.toHaveBeenCalled();
  });

  it("converte repetição semanal e horário escolhidos em cron no payload", async () => {
    const createTask = vi.fn().mockResolvedValue(true);
    mockTasks.mockReturnValue(baseHook({ createTask }));
    render(<TasksTab threadId="thread-1" />);
    fireEvent.click(screen.getByTestId("background-new-task"));

    fireEvent.change(screen.getByLabelText("background_field_name"), {
      target: { value: "Resumo semanal" },
    });
    fireEvent.change(screen.getByLabelText("background_field_instruction"), {
      target: { value: "Resuma a semana" },
    });
    fireEvent.change(screen.getByLabelText("background_repeat"), {
      target: { value: "weekly" },
    });
    fireEvent.change(screen.getByLabelText("background_time"), {
      target: { value: "14:30" },
    });
    fireEvent.click(screen.getByRole("button", { name: "background_friday" }));
    fireEvent.click(screen.getByRole("button", { name: "background_monday" }));
    await act(async () =>
      fireEvent.click(screen.getByTestId("background-create")),
    );

    await vi.waitFor(() =>
      expect(createTask).toHaveBeenCalledWith(
        expect.objectContaining({
          kind: "routine",
          trigger_type: "interval",
          trigger_config: { cron_expr: "30 14 * * 5" },
        }),
      ),
    );
  });

  it("permite selecionar intervalo por minutos sem expor cron", async () => {
    const createTask = vi.fn().mockResolvedValue(true);
    mockTasks.mockReturnValue(baseHook({ createTask }));
    render(<TasksTab threadId="thread-1" />);
    fireEvent.click(screen.getByTestId("background-new-task"));
    fireEvent.change(screen.getByLabelText("background_field_name"), {
      target: { value: "Checar fila" },
    });
    fireEvent.change(screen.getByLabelText("background_field_instruction"), {
      target: { value: "Verifique a fila" },
    });
    fireEvent.change(screen.getByLabelText("background_repeat"), {
      target: { value: "interval" },
    });
    fireEvent.change(screen.getByLabelText("background_interval_unit"), {
      target: { value: "minutes" },
    });
    fireEvent.change(screen.getByLabelText("background_interval_value"), {
      target: { value: "15" },
    });
    await act(async () =>
      fireEvent.click(screen.getByTestId("background-create")),
    );

    await vi.waitFor(() =>
      expect(createTask).toHaveBeenCalledWith(
        expect.objectContaining({
          trigger_config: { cron_expr: "*/15 * * * *" },
        }),
      ),
    );
  });

  it("agenda recorrência mensal no dia selecionado e horário escolhido", async () => {
    const createTask = vi.fn().mockResolvedValue(true);
    mockTasks.mockReturnValue(baseHook({ createTask }));
    render(<TasksTab threadId="thread-1" />);
    fireEvent.click(screen.getByTestId("background-new-task"));
    fireEvent.change(screen.getByLabelText("background_field_name"), {
      target: { value: "Resumo mensal" },
    });
    fireEvent.change(screen.getByLabelText("background_field_instruction"), {
      target: { value: "Resuma o mês" },
    });
    fireEvent.change(screen.getByLabelText("background_repeat"), {
      target: { value: "monthly" },
    });
    fireEvent.change(screen.getByLabelText("background_time"), {
      target: { value: "09:15" },
    });
    fireEvent.change(screen.getByLabelText("background_day_of_month"), {
      target: { value: "28" },
    });
    await act(async () =>
      fireEvent.click(screen.getByTestId("background-create")),
    );

    await vi.waitFor(() =>
      expect(createTask).toHaveBeenCalledWith(
        expect.objectContaining({
          trigger_config: { cron_expr: "15 9 28 * *" },
        }),
      ),
    );
  });

  it("edita nome, instrução e horário da tarefa existente via PATCH", async () => {
    const updateTask = vi.fn().mockResolvedValue(true);
    mockTasks.mockReturnValue(
      baseHook({
        updateTask,
        tasks: [
          {
            id: "task-1",
            session_id: "thread-1",
            workspace_id: null,
            kind: "routine",
            name: "Resumo diário",
            instruction: "Resuma o dia",
            trigger_type: "interval",
            trigger_config: { cron_expr: "0 9 * * *" },
            enabled: true,
            last_run_at: null,
            next_run_at: null,
          },
        ],
      }),
    );
    render(<TasksTab threadId="thread-1" />);
    fireEvent.click(screen.getByTestId("background-edit"));

    expect(screen.getByDisplayValue("Resumo diário")).toBeInTheDocument();
    expect(screen.getByDisplayValue("09:00")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("background_time"), {
      target: { value: "10:15" },
    });
    await act(async () =>
      fireEvent.click(screen.getByTestId("background-create")),
    );

    await vi.waitFor(() =>
      expect(updateTask).toHaveBeenCalledWith("task-1", {
        name: "Resumo diário",
        instruction: "Resuma o dia",
        trigger_config: { cron_expr: "15 10 * * *" },
        agent_profile_id: null,
      }),
    );
  });

  it("inclui o perfil de agente escolhido na criação da rotina", async () => {
    const createTask = vi.fn().mockResolvedValue(true);
    mockTasks.mockReturnValue(baseHook({ createTask }));
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => [
          {
            id: "profile-1",
            name: "Pesquisador",
            model_override: "local:small",
          },
        ],
      }),
    );
    render(<TasksTab threadId="thread-profile" />);
    fireEvent.click(screen.getByTestId("background-new-task"));
    fireEvent.change(screen.getByLabelText("background_field_name"), {
      target: { value: "Pesquisa diária" },
    });
    fireEvent.change(screen.getByLabelText("background_field_instruction"), {
      target: { value: "Pesquise notícias" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "background_advanced" }),
    );
    await screen.findByRole("option", { name: "Pesquisador · local:small" });
    fireEvent.change(screen.getByLabelText("background_agent_profile"), {
      target: { value: "profile-1" },
    });
    await act(async () =>
      fireEvent.click(screen.getByTestId("background-create")),
    );

    await vi.waitFor(() =>
      expect(createTask).toHaveBeenCalledWith(
        expect.objectContaining({ agent_profile_id: "profile-1" }),
      ),
    );
  });

  it("mostra o badge de subagente e esconde rodar-agora/toggle pra tarefa-âncora", () => {
    mockTasks.mockReturnValue(
      baseHook({
        tasks: [
          {
            id: "t1",
            session_id: "s1",
            workspace_id: null,
            kind: "subagent",
            name: "Subagente: coder",
            instruction: "",
            trigger_type: "subagent",
            trigger_config: { subagent_type: "coder" },
            enabled: true,
            last_run_at: null,
            next_run_at: null,
          },
        ],
      }),
    );

    render(<TasksTab threadId="t1" />);

    expect(
      screen.getAllByText("background_trigger_subagent").length,
    ).toBeGreaterThan(0);
    expect(screen.queryByTestId("background-run-now")).not.toBeInTheDocument();
  });

  it("run awaiting_approval mostra aprovar/rejeitar/cancelar e aprova via endpoint", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue({ ok: true, json: async () => ({}) });
    vi.stubGlobal("fetch", fetchMock);
    const refetch = vi.fn();

    mockTasks.mockReturnValue(
      baseHook({
        refetch,
        runs: [
          {
            id: "run-1",
            task_id: "t1",
            run_thread_id: "bg-t1-1",
            trigger_source: "manual",
            status: "awaiting_approval",
            summary: "aguardando terminal",
            started_at: "2025",
            finished_at: null,
          },
        ],
      }),
    );

    render(<TasksTab threadId="thr-1" />);

    const approve = screen.getByText("background_approve");
    expect(approve).toBeInTheDocument();
    expect(screen.getByText("background_reject")).toBeInTheDocument();
    expect(screen.getByText("background_cancel_run")).toBeInTheDocument();

    fireEvent.click(approve);
    expect(fetchMock).toHaveBeenCalledWith(
      "/sessions/thr-1/background/runs/run-1/resume",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ decision: "approve" }),
      }),
    );
    await vi.waitFor(() => expect(refetch).toHaveBeenCalledTimes(1));
    vi.unstubAllGlobals();
  });

  it("rejeitar envia decision='reject' e refetch depois; cancelar envia decision='cancel'", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue({ ok: true, json: async () => ({}) });
    vi.stubGlobal("fetch", fetchMock);
    const refetch = vi.fn();

    mockTasks.mockReturnValue(
      baseHook({
        refetch,
        runs: [
          {
            id: "run-2",
            task_id: "t1",
            run_thread_id: "bg-t1-2",
            trigger_source: "manual",
            status: "awaiting_approval",
            summary: "aguardando terminal",
            started_at: "2025",
            finished_at: null,
          },
        ],
      }),
    );

    render(<TasksTab threadId="thr-2" />);

    fireEvent.click(screen.getByText("background_reject"));
    expect(fetchMock).toHaveBeenCalledWith(
      "/sessions/thr-2/background/runs/run-2/resume",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ decision: "reject" }),
      }),
    );
    await vi.waitFor(() => expect(refetch).toHaveBeenCalledTimes(1));

    fireEvent.click(screen.getByText("background_cancel_run"));
    expect(fetchMock).toHaveBeenCalledWith(
      "/sessions/thr-2/background/runs/run-2/resume",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ decision: "cancel" }),
      }),
    );
    await vi.waitFor(() => expect(refetch).toHaveBeenCalledTimes(2));
    vi.unstubAllGlobals();
  });

  it("lista scrollável tem min-h-0 (evita overflow quando o painel é redimensionado pequeno)", () => {
    mockTasks.mockReturnValue(
      baseHook({
        tasks: [
          {
            id: "t1",
            session_id: "s1",
            workspace_id: null,
            kind: "cron",
            name: "Tarefa normal",
            instruction: "",
            trigger_type: "cron",
            trigger_config: {},
            enabled: true,
            last_run_at: null,
            next_run_at: null,
          },
        ],
      }),
    );

    const { container } = render(<TasksTab threadId="t1" />);

    const scrollable = container.querySelector(".overflow-y-auto");
    expect(scrollable).not.toBeNull();
    expect(scrollable?.className).toContain("min-h-0");
  });

  it("mantém rodar-agora e toggle pra tarefas normais (regressão)", () => {
    mockTasks.mockReturnValue(
      baseHook({
        tasks: [
          {
            id: "t2",
            session_id: "s1",
            workspace_id: null,
            kind: "routine",
            name: "Resumo diário",
            instruction: "Resuma o dia",
            trigger_type: "interval",
            trigger_config: { cron_expr: "0 9 * * *" },
            enabled: true,
            last_run_at: null,
            next_run_at: null,
          },
        ],
      }),
    );

    render(<TasksTab threadId="t1" />);

    expect(screen.getByTestId("background-run-now")).toBeInTheDocument();
  });

  describe("card de execução colapsado", () => {
    it("mostra o card fechado por padrão (aria-expanded=false)", () => {
      mockTasks.mockReturnValue(
        runsHook(
          "Command(update={'files': {'a.py': 'conteúdo bem longo...'}})",
        ),
      );

      render(<TasksTab threadId="t1" />);

      expect(
        screen.getByRole("button", { name: /background_status_done/ }),
      ).toHaveAttribute("aria-expanded", "false");
    });

    it("clicar no card expande e mostra o summary completo em <pre>", () => {
      const longSummary =
        "Command(update={'files': {'a.py': 'conteúdo bem longo que não cabe numa linha só'}})";
      mockTasks.mockReturnValue(runsHook(longSummary));

      render(<TasksTab threadId="t1" />);
      const toggle = screen.getByRole("button", {
        name: /background_status_done/,
      });
      fireEvent.click(toggle);

      expect(toggle).toHaveAttribute("aria-expanded", "true");
      const pre = document.querySelector("pre");
      expect(pre?.textContent).toBe(longSummary);
    });

    it("erro/borda: run sem summary não vira botão clicável (nada pra expandir)", () => {
      mockTasks.mockReturnValue(runsHook(""));

      render(<TasksTab threadId="t1" />);

      const toggle = screen.getByRole("button", {
        name: /background_status_done/,
      });
      expect(toggle).toBeDisabled();
    });

    it("múltiplos cards expandem independentemente", () => {
      mockTasks.mockReturnValue(
        baseHook({
          runs: [
            {
              id: "run-1",
              task_id: "t1",
              run_thread_id: "bg-t1-1",
              trigger_source: "manual",
              status: "done",
              summary: "resumo 1",
              started_at: "2025",
              finished_at: "2025",
            },
            {
              id: "run-2",
              task_id: "t1",
              run_thread_id: "bg-t1-2",
              trigger_source: "manual",
              status: "error",
              summary: "resumo 2",
              started_at: "2025",
              finished_at: "2025",
            },
          ],
        }),
      );

      render(<TasksTab threadId="t1" />);
      const toggles = screen.getAllByRole("button", {
        name: /background_status/,
      });
      fireEvent.click(toggles[0]);

      expect(toggles[0]).toHaveAttribute("aria-expanded", "true");
      expect(toggles[1]).toHaveAttribute("aria-expanded", "false");
    });
  });
});

const event = (eventType: string, runId?: string) => ({
  provider: "background",
  event_type: eventType,
  data: runId === undefined ? {} : { run_id: runId },
});

const setup = () => {
  sessionStorage.clear();
  mockTasks.mockReturnValue(baseHook());
  const info = vi.spyOn(useToastStore.getState(), "info");
  render(<TasksTab threadId="t1" />);
  return info;
};

describe("TasksTab — aviso de run em segundo plano", () => {
  it("o mesmo evento reentregue depois de uma reconexão avisa uma vez", () => {
    const info = setup();

    webhook.handler?.(event("background_run.done", "run-1"));
    webhook.handler?.(event("background_run.done", "run-1"));

    expect(info).toHaveBeenCalledTimes(1);
  });

  it("runs e estados diferentes avisam cada um", () => {
    const info = setup();

    webhook.handler?.(event("background_run.started", "run-1"));
    webhook.handler?.(event("background_run.done", "run-1"));
    webhook.handler?.(event("background_run.done", "run-2"));

    expect(info).toHaveBeenCalledTimes(3);
  });

  it("sem run_id não dá para identificar a repetição, então avisa", () => {
    const info = setup();

    webhook.handler?.(event("background_run.done"));
    webhook.handler?.(event("background_run.done"));

    expect(info).toHaveBeenCalledTimes(2);
  });

  it("eventos de outros provedores não avisam", () => {
    const info = setup();

    webhook.handler?.({ provider: "github", event_type: "push", data: {} });

    expect(info).not.toHaveBeenCalled();
  });
});
