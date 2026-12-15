// @vitest-environment jsdom
/**
 * Testes da ProviderRoutingTab (gateways Ollama e OpenRouter).
 *
 * Cobre:
 * - Ollama: lista de modelos registrados (vazia / populada), descoberta
 *   (host inacessível vs. host com modelos), registro/remoção (par de erro).
 * - OpenRouter: key não configurada mostra input; salvar key válida mostra
 *   badge configurada (par de erro: key rejeitada); busca no catálogo com
 *   key configurada e registro; remoção de key.
 */

import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";
import {
  act,
  render,
  screen,
  cleanup,
  fireEvent,
  waitFor,
  within,
} from "@testing-library/react";
import { ProviderRoutingTab } from "../provider-routing-tab";
import { AiModelsTab } from "../ai-models-tab";
import { APP_EVENTS } from "@/lib/events";
import { overwriteGetLocale, baseLocale } from "@/lib/paraglide/runtime";

afterEach(cleanup);
afterEach(() => overwriteGetLocale(() => baseLocale));
const initialDesktopBridge = window.vectora;
afterEach(() => {
  Object.defineProperty(window, "vectora", {
    configurable: true,
    value: initialDesktopBridge,
  });
});

function mockFetch(
  handlers: Partial<{
    registered: object[];
    ollamaConfig: {
      configured: boolean;
      base_url: string;
      api_key_configured: boolean;
      api_key_masked: string;
    };
    ollamaInstallError: string;
    discover: { reachable: boolean; models: object[] };
    registerOk: boolean;
    removeOk: boolean;
    openrouterStatus: { configured: boolean; masked: string };
    openrouterRegistered: object[];
    openrouterCatalog: object[];
    openrouterKeySaveOk: boolean;
    openrouterKeySaveDetail: string;
    openrouterRegisterOk: boolean;
    nineRouterStatus: {
      configured: boolean;
      base_url: string | null;
      masked: string;
    };
    nineRouterRegistered: object[];
    nineRouterDiscover: { reachable: boolean; models: object[] };
    nineRouterConfigSaveOk: boolean;
    nineRouterConfigSaveDetail: string;
    nineRouterRegisterOk: boolean;
    mediaModelsGet: { models: Record<string, string> } | null;
    mediaModelsPatch: { models: Record<string, string> };
    llamacppRuntimeStatus: {
      installed: boolean;
      path: string | null;
      files: string[];
      active_runtime?: string | null;
      runtimes: Array<{ id: string; asset: string }>;
    };
    llamacppRuntimeRemoveOk: boolean;
    llamacppStatus: {
      configured: boolean;
      config_saved: boolean;
      base_url: string;
      model: string;
      masked: string;
      mode: "managed" | "external";
    };
    llamacppConfigSaveOk: boolean;
    llamacppRegistered: object[];
    llamacppModels: { reachable: boolean; models: object[] };
    hfModels?: object[];
    hfMetadata?: object;
    dmrJob?: { id: string; status: string; error?: string | null };
    dmrHttpStatus?: object;
  }>,
) {
  global.fetch = vi
    .fn()
    .mockImplementation((url: string, init?: RequestInit) => {
      const method = init?.method;

      if (url === "/provider-routing/ollama/registered" && !method) {
        return Promise.resolve({
          ok: true,
          json: async () => handlers.registered ?? [],
        } as Response);
      }
      if (url === "/provider-routing/ollama/config" && !method) {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            ...(handlers.ollamaConfig ?? {
              configured: false,
              base_url: "http://127.0.0.1:11434",
              api_key_configured: false,
              api_key_masked: "",
            }),
          }),
        } as Response);
      }
      if (url === "/provider-routing/ollama/config" && method === "POST") {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            configured: true,
            base_url: "https://ollama.example/v1",
            api_key_configured: true,
            api_key_masked: "sk-test•••1234",
          }),
        } as Response);
      }
      if (url === "/provider-routing/ollama/config" && method === "DELETE") {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            configured: false,
            base_url: "http://127.0.0.1:11434",
            api_key_configured: false,
            api_key_masked: "",
          }),
        } as Response);
      }
      if (url === "/provider-routing/ollama/test" && method === "POST") {
        return Promise.resolve({
          ok: true,
          json: async () => ({ status: "ok", models: [] }),
        } as Response);
      }
      if (url === "/provider-routing/ollama/models") {
        return Promise.resolve({
          ok: true,
          json: async () =>
            handlers.discover ?? { reachable: false, models: [] },
        } as Response);
      }
      if (url === "/provider-routing/ollama/runtime/status") {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            installed: false,
            reachable: false,
            state: "missing",
          }),
        } as Response);
      }
      if (
        url === "/provider-routing/ollama/runtime/install" &&
        method === "POST"
      ) {
        const detail = handlers.ollamaInstallError ?? "instalação falhou";
        return Promise.resolve({
          ok: false,
          status: 501,
          json: async () => ({ detail }),
        } as Response);
      }
      if (url === "/provider-routing/ollama/registered" && method === "POST") {
        return Promise.resolve({
          ok: handlers.registerOk ?? true,
          status: handlers.registerOk === false ? 500 : 200,
          json: async () => ({
            id: "new-id",
            tag: "qwen3:8b",
            created_at: "now",
          }),
        } as Response);
      }
      if (
        typeof url === "string" &&
        url.startsWith("/provider-routing/ollama/registered/")
      ) {
        return Promise.resolve({
          ok: handlers.removeOk ?? true,
          status: handlers.removeOk === false ? 500 : 200,
          json: async () => ({ ok: true }),
        } as Response);
      }
      if (url === "/provider-routing/openrouter/status") {
        return Promise.resolve({
          ok: true,
          json: async () =>
            handlers.openrouterStatus ?? { configured: false, masked: "" },
        } as Response);
      }
      if (url === "/provider-routing/openrouter/key" && method === "POST") {
        const ok = handlers.openrouterKeySaveOk ?? true;
        return Promise.resolve({
          ok,
          status: ok ? 200 : 400,
          json: async () =>
            ok
              ? { configured: true, masked: "sk-or-•••cdef" }
              : { detail: handlers.openrouterKeySaveDetail ?? "Key rejeitada" },
        } as Response);
      }
      if (url === "/provider-routing/openrouter/key" && method === "DELETE") {
        return Promise.resolve({
          ok: true,
          json: async () => ({ configured: false, masked: "" }),
        } as Response);
      }
      if (
        typeof url === "string" &&
        url.startsWith("/provider-routing/openrouter/models")
      ) {
        return Promise.resolve({
          ok: true,
          json: async () => ({ models: handlers.openrouterCatalog ?? [] }),
        } as Response);
      }
      if (url === "/provider-routing/openrouter/registered" && !method) {
        return Promise.resolve({
          ok: true,
          json: async () => handlers.openrouterRegistered ?? [],
        } as Response);
      }
      if (
        url === "/provider-routing/openrouter/registered" &&
        method === "POST"
      ) {
        const ok = handlers.openrouterRegisterOk ?? true;
        return Promise.resolve({
          ok,
          status: ok ? 200 : 500,
          json: async () => ({
            id: "or-new-id",
            tag: "openai/gpt-4o",
            created_at: "now",
          }),
        } as Response);
      }
      if (
        typeof url === "string" &&
        url.startsWith("/provider-routing/openrouter/registered/")
      ) {
        return Promise.resolve({
          ok: true,
          json: async () => ({ ok: true }),
        } as Response);
      }
      if (url === "/provider-routing/nine-router/status") {
        // Default: não configurado — a seção fica visível mas sem o botão
        // "Detectar modelos" (só aparece quando `status.configured`),
        // evitando ambiguidade com o mesmo botão da seção Ollama nos
        // testes que não são sobre 9Router.
        return Promise.resolve({
          ok: true,
          json: async () =>
            handlers.nineRouterStatus ?? {
              configured: false,
              base_url: null,
              masked: "",
            },
        } as Response);
      }
      if (url === "/provider-routing/llamacpp/status") {
        return Promise.resolve({
          ok: true,
          json: async () =>
            handlers.llamacppStatus ?? {
              configured: false,
              config_saved: false,
              base_url: "http://127.0.0.1:8080/v1",
              model: "",
              masked: "",
              mode: "external",
            },
        } as Response);
      }
      if (url === "/provider-routing/llamacpp/config" && method === "POST") {
        const ok = handlers.llamacppConfigSaveOk ?? true;
        return Promise.resolve({
          ok,
          status: ok ? 200 : 400,
          json: async () =>
            ok
              ? {
                  configured: true,
                  config_saved: true,
                  base_url: "http://127.0.0.1:8080/v1",
                  model: "",
                  masked: "bear•••cret",
                  mode: "external",
                }
              : { detail: "Configuração rejeitada" },
        } as Response);
      }
      if (url === "/provider-routing/llamacpp/config" && method === "DELETE") {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            configured: false,
            config_saved: false,
            base_url: "http://127.0.0.1:8080/v1",
            model: "",
            masked: "",
            mode: "managed",
          }),
        } as Response);
      }
      if (url === "/provider-routing/llamacpp/registered" && !method) {
        return Promise.resolve({
          ok: true,
          json: async () => handlers.llamacppRegistered ?? [],
        } as Response);
      }
      if (
        url === "/provider-routing/llamacpp/registered" &&
        method === "POST"
      ) {
        return Promise.resolve({ ok: true, status: 200 } as Response);
      }
      if (
        typeof url === "string" &&
        url.startsWith("/provider-routing/llamacpp/registered/")
      ) {
        return Promise.resolve({ ok: true, status: 200 } as Response);
      }
      if (url === "/provider-routing/llamacpp/models") {
        return Promise.resolve({
          ok: true,
          json: async () =>
            handlers.llamacppModels ?? { reachable: false, models: [] },
        } as Response);
      }
      if (url === "/provider-routing/nine-router/config" && method === "POST") {
        const ok = handlers.nineRouterConfigSaveOk ?? true;
        return Promise.resolve({
          ok,
          status: ok ? 200 : 400,
          json: async () =>
            ok
              ? {
                  configured: true,
                  base_url: "http://localhost:20128/v1",
                  masked: "9r-•••cdef",
                }
              : {
                  detail:
                    handlers.nineRouterConfigSaveDetail ?? "Config rejeitada",
                },
        } as Response);
      }
      if (
        url === "/provider-routing/nine-router/config" &&
        method === "DELETE"
      ) {
        return Promise.resolve({
          ok: true,
          json: async () => ({
            configured: false,
            base_url: null,
            masked: "",
          }),
        } as Response);
      }
      if (url === "/provider-routing/nine-router/models") {
        return Promise.resolve({
          ok: true,
          json: async () =>
            handlers.nineRouterDiscover ?? { reachable: false, models: [] },
        } as Response);
      }
      if (url === "/provider-routing/nine-router/registered" && !method) {
        return Promise.resolve({
          ok: true,
          json: async () => handlers.nineRouterRegistered ?? [],
        } as Response);
      }
      if (
        url === "/provider-routing/nine-router/registered" &&
        method === "POST"
      ) {
        const ok = handlers.nineRouterRegisterOk ?? true;
        return Promise.resolve({
          ok,
          status: ok ? 200 : 500,
          json: async () => ({
            id: "nr-new-id",
            tag: "cc/claude-opus-4-7",
            created_at: "now",
          }),
        } as Response);
      }
      if (
        typeof url === "string" &&
        url.startsWith("/provider-routing/nine-router/registered/")
      ) {
        return Promise.resolve({
          ok: true,
          json: async () => ({ ok: true }),
        } as Response);
      }
      if (url === "/admin/media-models" && !method) {
        const body = handlers.mediaModelsGet;
        return Promise.resolve({
          ok: body !== null,
          status: body === null ? 500 : 200,
          json: async () => body ?? {},
        } as Response);
      }
      if (
        typeof url === "string" &&
        url.startsWith("/provider-routing/huggingface/models?q=")
      ) {
        return Promise.resolve({
          ok: true,
          json: async () => ({ models: handlers.hfModels ?? [] }),
        } as Response);
      }
      if (
        typeof url === "string" &&
        url.startsWith("/provider-routing/huggingface/models/")
      ) {
        return Promise.resolve({
          ok: true,
          json: async () =>
            handlers.hfMetadata ?? { id: "owner/model", files: [] },
        } as Response);
      }
      if (url === "/provider-routing/dmr/models/jobs" && method === "POST") {
        return Promise.resolve({
          ok: true,
          json: async () =>
            handlers.dmrJob ?? { id: "a".repeat(32), status: "completed" },
        } as Response);
      }
      if (url === "/provider-routing/dmr/models/jobs" && !method) {
        return Promise.resolve({
          ok: true,
          json: async () => [],
        } as Response);
      }
      if (url === "/provider-routing/dmr/http-status") {
        return Promise.resolve({
          ok: true,
          json: async () =>
            handlers.dmrHttpStatus ?? {
              configured: false,
              base_url: "http://127.0.0.1:12434",
              model: "",
              reachable: false,
              contract: null,
              models: [],
              managed_models: [],
              state: "stopped",
              platform: "linux",
              architecture: "x64",
              backend: null,
              capabilities: {
                cpus: null,
                memory_bytes: null,
                runtimes: [],
                gpu_backends: [],
                warnings: [],
              },
            },
        } as Response);
      }
      if (
        typeof url === "string" &&
        url.startsWith("/provider-routing/dmr/models/jobs/") &&
        !url.endsWith("/retry")
      ) {
        return Promise.resolve({
          ok: true,
          json: async () =>
            handlers.dmrJob ?? { id: "a".repeat(32), status: "completed" },
        } as Response);
      }
      if (url === "/provider-routing/llamacpp/runtime/status") {
        return Promise.resolve({
          ok: true,
          json: async () =>
            handlers.llamacppRuntimeStatus ?? {
              installed: false,
              path: null,
              files: [],
              runtimes: [],
            },
        } as Response);
      }
      if (
        typeof url === "string" &&
        url.startsWith("/provider-routing/llamacpp/runtime/") &&
        method === "DELETE"
      ) {
        return Promise.resolve({
          ok: handlers.llamacppRuntimeRemoveOk ?? true,
          status: handlers.llamacppRuntimeRemoveOk === false ? 409 : 200,
          json: async () => ({ ok: true }),
        } as Response);
      }
      if (url === "/admin/media-models" && method === "PATCH") {
        return Promise.resolve({
          ok: true,
          json: async () => handlers.mediaModelsPatch ?? { models: {} },
        } as Response);
      }
      return Promise.resolve({
        ok: false,
        status: 404,
        json: async () => ({}),
      } as Response);
    });
}

describe("ProviderRoutingTab - Hugging Face", () => {
  beforeEach(() => {
    overwriteGetLocale(() => "pt");
  });

  it("oferece uma única ação de instalação para cada modelo", async () => {
    mockFetch({
      registered: [],
      hfModels: [
        {
          id: "owner/model",
          name: "Modelo",
          format: "GGUF",
          compatibility: "provável",
        },
      ],
      hfMetadata: {
        id: "owner/model",
        revision: "abc123",
        license: "mit",
        downloads: 12,
        files: [{ rfilename: "model.Q4_K_M.gguf", format: "GGUF" }],
      },
    });
    render(<ProviderRoutingTab />);
    fireEvent.click(await screen.findByRole("button", { name: /^buscar$/i }));
    expect(await screen.findByText("owner/model")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /baixar modelo/i })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /instalar modelo/i }));
    expect(await screen.findByText(/mit/i)).toBeTruthy();
  });

  it("pesquisa referências Hugging Face do Docker Model Runner sem exigir GGUF", async () => {
    mockFetch({
      registered: [],
      hfModels: [
        {
          id: "Qwen/Qwen3-0.6B",
          name: "Qwen3",
          compatibility: "não verificada",
          format: "",
        },
      ],
    });
    render(<ProviderRoutingTab />);

    const runtime = await screen.findByLabelText(
      "Runtime do modelo Hugging Face",
    );
    fireEvent.change(runtime, { target: { value: "dmr" } });
    fireEvent.click(screen.getByRole("button", { name: /^buscar$/i }));

    expect(await screen.findByText("Qwen/Qwen3-0.6B")).toBeTruthy();
    expect(
      (
        global.fetch as unknown as { mock: { calls: unknown[][] } }
      ).mock.calls.some(
        ([url]) =>
          typeof url === "string" &&
          url.includes("/provider-routing/huggingface/models?") &&
          url.includes("provider=dmr"),
      ),
    ).toBe(true);
  });

  it("instala um modelo DMR sem exigir arquivo GGUF selecionado", async () => {
    mockFetch({
      registered: [],
      hfModels: [{ id: "Qwen/Qwen3-0.6B", name: "Qwen3", format: "" }],
      hfMetadata: { id: "Qwen/Qwen3-0.6B", files: [] },
      dmrJob: { id: "a".repeat(32), status: "completed" },
    });
    render(<ProviderRoutingTab />);
    fireEvent.change(
      await screen.findByLabelText("Runtime do modelo Hugging Face"),
      {
        target: { value: "dmr" },
      },
    );
    fireEvent.click(screen.getByRole("button", { name: /^buscar$/i }));
    fireEvent.click(
      await screen.findByRole("button", { name: /instalar modelo/i }),
    );
    await screen.findByDisplayValue("hf.co/Qwen/Qwen3-0.6B");
    const installButtons = await screen.findAllByRole("button", {
      name: /instalar modelo/i,
    });
    fireEvent.click(installButtons.at(-1)!);
    await waitFor(() => {
      expect(
        (
          global.fetch as unknown as { mock: { calls: unknown[][] } }
        ).mock.calls.some(
          ([url, init]) =>
            url === "/provider-routing/dmr/models/jobs" &&
            (init as RequestInit)?.method === "POST",
        ),
      ).toBe(true);
    });
  });
});

describe("ProviderRoutingTab — Docker Model Runner runtime", () => {
  beforeEach(() => {
    overwriteGetLocale(() => "pt");
    mockFetch({ registered: [] });
  });

  it("expõe instalação do runner Engine e a executa pelo bridge desktop", async () => {
    const ensureRunner = vi.fn(async () => ({
      id: "dmr-install",
      operation: "install_runner" as const,
      reference: "",
      status: "completed" as const,
      phase: "completed" as const,
      progress: 100,
    }));
    const bridge = {
      detect: vi.fn(async () => ({
        status: "stopped" as const,
        docker: true,
        plugin: true,
        runner: false,
        desktop: false,
      })),
      list: vi.fn(async () => ({ version: 1 as const, models: {} })),
      ensureRunner,
      getOperation: vi.fn(),
      cancel: vi.fn(async () => true),
      prepare: vi.fn(),
      start: vi.fn(),
      stop: vi.fn(),
      remove: vi.fn(),
      listOperations: vi.fn(async () => []),
    };
    Object.defineProperty(window, "vectora", {
      configurable: true,
      value: { dmr: bridge },
    });

    render(<ProviderRoutingTab />);
    fireEvent.click(
      await screen.findByRole("button", {
        name: "Instalar Docker Model Runner",
      }),
    );

    await waitFor(() => expect(ensureRunner).toHaveBeenCalledTimes(1));
  });

  it("exibe configuração salva e permite editá-la no formato compartilhado", async () => {
    mockFetch({
      registered: [],
      dmrHttpStatus: {
        configured: true,
        base_url: "http://127.0.0.1:12434",
        model: "ai/qwen3",
        reachable: false,
        contract: null,
        models: [],
        managed_models: [],
        state: "stopped",
        platform: "linux",
        architecture: "x64",
        backend: null,
        capabilities: {
          cpus: null,
          memory_bytes: null,
          runtimes: [],
          gpu_backends: [],
          warnings: [],
        },
      },
    });
    render(<ProviderRoutingTab />);
    const card = screen
      .getByRole("heading", { name: /docker model runner/i })
      .closest(".rounded-lg.border") as HTMLElement;

    expect(
      await within(card).findByText(/127\.0\.0\.1:12434 · ai\/qwen3/),
    ).toBeTruthy();
    fireEvent.click(within(card).getByRole("button", { name: /editar/i }));
    expect(
      within(card).getByLabelText(/endpoint do docker model runner/i),
    ).toBeTruthy();
  });

  it("expõe a instalação do plugin oficial quando o host Linux a suporta", async () => {
    const ensureRunner = vi.fn(async () => ({
      id: "dmr-plugin-install",
      operation: "install_plugin" as const,
      reference: "",
      status: "completed" as const,
      phase: "completed" as const,
      progress: 100,
    }));
    Object.defineProperty(window, "vectora", {
      configurable: true,
      value: {
        dmr: {
          detect: vi.fn(async () => ({
            status: "plugin_unavailable" as const,
            docker: true,
            plugin: false,
            runner: false,
            pluginInstallSupported: true,
          })),
          list: vi.fn(async () => ({ version: 1 as const, models: {} })),
          ensureRunner,
          getOperation: vi.fn(),
          cancel: vi.fn(async () => true),
          prepare: vi.fn(),
          start: vi.fn(),
          stop: vi.fn(),
          remove: vi.fn(),
          listOperations: vi.fn(async () => []),
        },
      },
    });

    render(<ProviderRoutingTab />);
    fireEvent.click(
      await screen.findByRole("button", {
        name: "Instalar Docker Model Runner",
      }),
    );

    await waitFor(() => expect(ensureRunner).toHaveBeenCalledTimes(1));
  });
});

describe("ProviderRoutingTab — Ollama", () => {
  beforeEach(() => {
    overwriteGetLocale(() => "pt");
    mockFetch({ registered: [] });
  });

  it("mostra estado vazio quando nenhum modelo está registrado", async () => {
    render(<ProviderRoutingTab />);
    await waitFor(() => {
      // Ollama, OpenRouter e 9Router exibem esta mensagem de estado vazio.
      expect(screen.getAllByText(/nenhum modelo registrado/i).length).toBe(3);
    });
  });

  it("lista modelos já registrados", async () => {
    mockFetch({
      registered: [{ id: "1", tag: "qwen3:8b", created_at: "now" }],
    });
    render(<ProviderRoutingTab />);
    await waitFor(() => {
      expect(screen.getByText("qwen3:8b")).toBeTruthy();
    });
  });

  it("salva endpoint e chave Bearer no provider Ollama", async () => {
    mockFetch({ registered: [] });
    render(<ProviderRoutingTab />);
    const card = screen
      .getByRole("heading", { name: /ollama/i })
      .closest(".rounded-lg.border") as HTMLElement;
    fireEvent.change(
      await within(card).findByLabelText(/endpoint do ollama/i),
      {
        target: { value: "https://ollama.example/v1" },
      },
    );
    fireEvent.change(await within(card).findByLabelText(/chave bearer/i), {
      target: { value: "sk-test-secret" },
    });
    fireEvent.click(
      within(card).getByRole("button", { name: /salvar configuração/i }),
    );
    await waitFor(() => {
      const calls = vi.mocked(fetch).mock.calls;
      const saveCall = calls.find(
        ([url, init]) =>
          url === "/provider-routing/ollama/config" && init?.method === "POST",
      );
      expect(saveCall).toBeTruthy();
      expect(JSON.parse(String(saveCall?.[1]?.body))).toMatchObject({
        base_url: "https://ollama.example/v1",
        api_key: "sk-test-secret",
      });
      expect(within(card).getByText(/ollama\.example\/v1/)).toBeTruthy();
      expect(within(card).getByText(/sk-test•••1234/)).toBeTruthy();
      expect(
        within(card).queryByLabelText(/chave bearer/i),
      ).not.toBeInTheDocument();
    });
  });

  it("desconecta Ollama e volta ao formulário de configuração", async () => {
    mockFetch({
      registered: [],
      ollamaConfig: {
        configured: true,
        base_url: "https://ollama.example/v1",
        api_key_configured: true,
        api_key_masked: "sk-test•••1234",
      },
    });
    render(<ProviderRoutingTab />);
    const card = screen
      .getByRole("heading", { name: /ollama/i })
      .closest(".rounded-lg.border") as HTMLElement;
    fireEvent.click(
      await within(card).findByRole("button", { name: /desconectar/i }),
    );
    await waitFor(() =>
      expect(within(card).getByLabelText(/chave bearer/i)).toBeTruthy(),
    );
  });

  it("descoberta com host inacessível exibe aviso, sem crashar", async () => {
    mockFetch({ registered: [], discover: { reachable: false, models: [] } });
    render(<ProviderRoutingTab />);
    const ollamaCard = screen
      .getByRole("heading", { name: /ollama/i })
      .closest(".rounded-lg.border");
    if (!ollamaCard) throw new Error("Ollama card not found");
    fireEvent.click(
      within(ollamaCard as HTMLElement).getByRole("button", {
        name: /detectar/i,
      }),
    );
    await waitFor(() => {
      expect(screen.getByText(/n[ãa]o consegui alcan[çc]ar/i)).toBeTruthy();
    });
  });

  it("mostra o detalhe da API quando a instalação gerenciada falha", async () => {
    mockFetch({
      registered: [],
      ollamaInstallError: "pacote Linux incompatível",
    });
    render(<ProviderRoutingTab />);

    fireEvent.click(
      await screen.findByRole("button", { name: /instalar ollama/i }),
    );
    expect(await screen.findByText("pacote Linux incompatível")).toBeTruthy();
  });

  it("descoberta com host acessível lista modelos e permite registrar", async () => {
    mockFetch({
      registered: [],
      discover: {
        reachable: true,
        models: [{ name: "qwen3:8b", size: 123, modified_at: null }],
      },
      registerOk: true,
    });
    render(<ProviderRoutingTab />);
    const ollamaCard = screen
      .getByRole("heading", { name: /ollama/i })
      .closest(".rounded-lg.border");
    if (!ollamaCard) throw new Error("Ollama card not found");
    fireEvent.click(
      within(ollamaCard as HTMLElement).getByRole("button", {
        name: /detectar/i,
      }),
    );
    await waitFor(() => screen.getByText("qwen3:8b"));

    fireEvent.click(screen.getByRole("button", { name: /registrar/i }));
    await waitFor(() => {
      expect(screen.getAllByText("qwen3:8b").length).toBeGreaterThan(0);
    });
  });

  it("erro ao registrar exibe mensagem, não trava a UI", async () => {
    mockFetch({
      registered: [],
      discover: {
        reachable: true,
        models: [{ name: "qwen3:8b", size: 123, modified_at: null }],
      },
      registerOk: false,
    });
    render(<ProviderRoutingTab />);
    const ollamaCard = screen
      .getByRole("heading", { name: /ollama/i })
      .closest(".rounded-lg.border");
    if (!ollamaCard) throw new Error("Ollama card not found");
    fireEvent.click(
      within(ollamaCard as HTMLElement).getByRole("button", {
        name: /detectar/i,
      }),
    );
    await waitFor(() => screen.getByText("qwen3:8b"));

    fireEvent.click(screen.getByRole("button", { name: /registrar/i }));
    await waitFor(() => {
      expect(screen.getByText(/erro ao registrar/i)).toBeTruthy();
    });
  });

  it("remove um modelo registrado", async () => {
    mockFetch({
      registered: [{ id: "1", tag: "qwen3:8b", created_at: "now" }],
      removeOk: true,
    });
    const { container } = render(<ProviderRoutingTab />);
    await waitFor(() => screen.getByText("qwen3:8b"));

    const removeBtn = container.querySelector(
      "button.hover\\:text-destructive",
    );
    expect(removeBtn).toBeTruthy();
    fireEvent.click(removeBtn!);

    await waitFor(() => {
      expect(screen.queryByText("qwen3:8b")).not.toBeInTheDocument();
    });
  });

  it("erro ao remover mantém o modelo na lista e mostra mensagem", async () => {
    mockFetch({
      registered: [{ id: "1", tag: "qwen3:8b", created_at: "now" }],
      removeOk: false,
    });
    const { container } = render(<ProviderRoutingTab />);
    await waitFor(() => screen.getByText("qwen3:8b"));

    const removeBtn = container.querySelector(
      "button.hover\\:text-destructive",
    );
    fireEvent.click(removeBtn!);

    await waitFor(() => {
      expect(screen.getByText(/erro ao remover/i)).toBeTruthy();
    });
    expect(screen.getByText("qwen3:8b")).toBeTruthy();
  });
});

describe("ProviderRoutingTab — OpenRouter", () => {
  beforeEach(() => {
    overwriteGetLocale(() => "pt");
  });

  it("mostra input de key quando não configurada", async () => {
    mockFetch({ openrouterStatus: { configured: false, masked: "" } });
    render(<ProviderRoutingTab />);
    await waitFor(() => {
      expect(screen.getByPlaceholderText(/sk-or-v1/i)).toBeTruthy();
    });
  });

  it("salva key válida e mostra badge configurada", async () => {
    mockFetch({
      openrouterStatus: { configured: false, masked: "" },
      openrouterKeySaveOk: true,
    });
    render(<ProviderRoutingTab />);
    const input = await screen.findByPlaceholderText(/sk-or-v1/i);
    const card = screen
      .getByRole("heading", { name: /openrouter/i })
      .closest(".rounded-lg.border") as HTMLElement;
    fireEvent.change(input, { target: { value: "sk-or-v1-abcdef" } });
    fireEvent.click(
      within(card).getByRole("button", { name: /salvar configuração/i }),
    );

    await waitFor(() => {
      expect(
        screen.getByText("Configurado", {
          selector: '[data-slot="settings-status"]',
        }),
      ).toBeTruthy();
      expect(screen.getByText("sk-or-•••cdef")).toBeTruthy();
    });
  });

  it("key rejeitada pela OpenRouter exibe mensagem, não salva", async () => {
    mockFetch({
      openrouterStatus: { configured: false, masked: "" },
      openrouterKeySaveOk: false,
      openrouterKeySaveDetail: "Key rejeitada pela OpenRouter (HTTP 401)",
    });
    render(<ProviderRoutingTab />);
    const input = await screen.findByPlaceholderText(/sk-or-v1/i);
    const card = screen
      .getByRole("heading", { name: /openrouter/i })
      .closest(".rounded-lg.border") as HTMLElement;
    fireEvent.change(input, { target: { value: "bad-key" } });
    fireEvent.click(
      within(card).getByRole("button", { name: /salvar configuração/i }),
    );

    await waitFor(() => {
      expect(screen.getByText(/key rejeitada/i)).toBeTruthy();
    });
    expect(screen.getByPlaceholderText(/sk-or-v1/i)).toBeTruthy();
  });

  it("com key configurada, busca no catálogo e registra um modelo", async () => {
    mockFetch({
      openrouterStatus: { configured: true, masked: "sk-or-•••cdef" },
      openrouterCatalog: [
        { id: "openai/gpt-4o", name: "GPT-4o", context_length: 128000 },
      ],
      openrouterRegisterOk: true,
    });
    render(<ProviderRoutingTab />);
    const search = await screen.findByPlaceholderText(/buscar modelo/i);
    fireEvent.change(search, { target: { value: "gpt-4o" } });

    await waitFor(
      () => {
        expect(screen.getByText("openai/gpt-4o")).toBeTruthy();
      },
      { timeout: 2000 },
    );

    const registerButtons = screen.getAllByRole("button", {
      name: /^registrar$/i,
    });
    fireEvent.click(registerButtons[0]);

    await waitFor(() => {
      expect(screen.getAllByText("openai/gpt-4o").length).toBeGreaterThan(0);
    });
  });

  it("desconecta OpenRouter e permite configurar novamente", async () => {
    mockFetch({
      openrouterStatus: { configured: true, masked: "sk-or-•••cdef" },
    });
    render(<ProviderRoutingTab />);
    await waitFor(() => screen.getByText("sk-or-•••cdef"));

    fireEvent.click(screen.getByRole("button", { name: /desconectar/i }));

    await waitFor(() => {
      expect(screen.getByPlaceholderText(/sk-or-v1/i)).toBeTruthy();
    });
  });
});

describe("ProviderRoutingTab — 9Router", () => {
  beforeEach(() => {
    overwriteGetLocale(() => "pt");
  });

  it("mostra inputs de endpoint e key quando não configurado", async () => {
    mockFetch({
      nineRouterStatus: { configured: false, base_url: null, masked: "" },
    });
    render(<ProviderRoutingTab />);
    await waitFor(() => {
      expect(screen.getByPlaceholderText(/localhost:20128/i)).toBeTruthy();
    });
  });

  it("conecta com endpoint+key válidos e mostra badge configurado", async () => {
    mockFetch({
      nineRouterStatus: { configured: false, base_url: null, masked: "" },
      nineRouterConfigSaveOk: true,
    });
    render(<ProviderRoutingTab />);
    const urlInput = await screen.findByPlaceholderText(/localhost:20128/i);
    fireEvent.change(urlInput, {
      target: { value: "http://localhost:20128/v1" },
    });
    const keyInput = screen.getByPlaceholderText(/9router/i);
    fireEvent.change(keyInput, { target: { value: "9r-abcdef" } });
    fireEvent.click(screen.getByRole("button", { name: /conectar/i }));

    await waitFor(() => {
      expect(screen.getByText(/^configurado$/i)).toBeTruthy();
      expect(screen.getByText(/9r-•••cdef/)).toBeTruthy();
    });
  });

  it("configuração rejeitada exibe mensagem, não conecta", async () => {
    mockFetch({
      nineRouterStatus: { configured: false, base_url: null, masked: "" },
      nineRouterConfigSaveOk: false,
      nineRouterConfigSaveDetail: "base_url vazia",
    });
    render(<ProviderRoutingTab />);
    const urlInput = await screen.findByPlaceholderText(/localhost:20128/i);
    fireEvent.change(urlInput, {
      target: { value: "http://localhost:20128/v1" },
    });
    const keyInput = screen.getByPlaceholderText(/9router/i);
    fireEvent.change(keyInput, { target: { value: "9r-abcdef" } });
    fireEvent.click(screen.getByRole("button", { name: /conectar/i }));

    await waitFor(() => {
      expect(screen.getByText(/base_url vazia/i)).toBeTruthy();
    });
    expect(screen.getByPlaceholderText(/localhost:20128/i)).toBeTruthy();
  });

  it("com config configurada, detecta modelos e registra", async () => {
    mockFetch({
      nineRouterStatus: {
        configured: true,
        base_url: "http://localhost:20128/v1",
        masked: "9r-•••cdef",
      },
      nineRouterDiscover: {
        reachable: true,
        models: [{ id: "cc/claude-opus-4-7", name: "Claude Opus 4.7" }],
      },
      nineRouterRegisterOk: true,
    });
    render(<ProviderRoutingTab />);
    // Ollama também tem um botão "Detectar modelos" — escopa pela seção
    // 9Router (via o título) pra não clicar no botão errado.
    const nineRouterHeading = await screen.findByRole("heading", {
      name: /^9router/i,
    });
    const nineRouterSection = nineRouterHeading.closest(
      "div.rounded-lg.border",
    )!;
    fireEvent.click(
      within(nineRouterSection as HTMLElement).getByRole("button", {
        name: /detectar/i,
      }),
    );
    await waitFor(() => screen.getByText("cc/claude-opus-4-7"));

    fireEvent.click(screen.getByRole("button", { name: /registrar/i }));
    await waitFor(() => {
      expect(screen.getAllByText("cc/claude-opus-4-7").length).toBeGreaterThan(
        0,
      );
    });
  });

  it("já configurado, detecta modelos automaticamente sem clicar no botão", async () => {
    // Regressão de UX: diferente do OpenRouter (busca ao digitar, sem botão),
    // o 9Router só listava modelos depois de clicar "Detectar modelos" — a
    // seção fica configurada e a lista deve aparecer sozinha, sem interação.
    mockFetch({
      nineRouterStatus: {
        configured: true,
        base_url: "http://localhost:20128/v1",
        masked: "9r-•••cdef",
      },
      nineRouterDiscover: {
        reachable: true,
        models: [{ id: "cc/claude-opus-4-7", name: "Claude Opus 4.7" }],
      },
    });
    render(<ProviderRoutingTab />);

    await waitFor(() => {
      expect(screen.getByText("cc/claude-opus-4-7")).toBeTruthy();
    });
  });

  it("proxy inacessível é detectado automaticamente, sem exigir clique", async () => {
    mockFetch({
      nineRouterStatus: {
        configured: true,
        base_url: "http://localhost:20128/v1",
        masked: "9r-•••cdef",
      },
      nineRouterDiscover: { reachable: false, models: [] },
    });
    render(<ProviderRoutingTab />);

    await waitFor(() => {
      expect(
        screen.getByText(/n[ãa]o consegui alcan[çc]ar o 9router/i),
      ).toBeTruthy();
    });
  });

  it("com mais de 5 modelos detectados, filtra a lista pela busca", async () => {
    const models = [
      "cc/claude-opus-4-7",
      "cc/claude-sonnet-5",
      "openai/gpt-5",
      "openai/gpt-5-mini",
      "google/gemini-3-pro",
      "google/gemini-3-flash",
    ].map((id) => ({ id, name: id }));
    mockFetch({
      nineRouterStatus: {
        configured: true,
        base_url: "http://localhost:20128/v1",
        masked: "9r-•••cdef",
      },
      nineRouterDiscover: { reachable: true, models },
    });
    render(<ProviderRoutingTab />);
    const nineRouterHeading = await screen.findByRole("heading", {
      name: /^9router/i,
    });
    const nineRouterSection = nineRouterHeading.closest(
      "div.rounded-lg.border",
    )!;
    fireEvent.click(
      within(nineRouterSection as HTMLElement).getByRole("button", {
        name: /detectar/i,
      }),
    );
    await waitFor(() => screen.getByText("cc/claude-opus-4-7"));

    const searchInput = within(
      nineRouterSection as HTMLElement,
    ).getByPlaceholderText(/filtrar modelos/i);
    fireEvent.change(searchInput, { target: { value: "gemini" } });

    await waitFor(() => {
      expect(screen.getByText("google/gemini-3-pro")).toBeTruthy();
      expect(screen.getByText("google/gemini-3-flash")).toBeTruthy();
      expect(screen.queryByText("cc/claude-opus-4-7")).toBeNull();
      expect(screen.queryByText("openai/gpt-5")).toBeNull();
    });
  });

  it("busca sem nenhum resultado mostra mensagem, não lista vazia silenciosa", async () => {
    const models = [
      "cc/claude-opus-4-7",
      "cc/claude-sonnet-5",
      "openai/gpt-5",
      "openai/gpt-5-mini",
      "google/gemini-3-pro",
      "google/gemini-3-flash",
    ].map((id) => ({ id, name: id }));
    mockFetch({
      nineRouterStatus: {
        configured: true,
        base_url: "http://localhost:20128/v1",
        masked: "9r-•••cdef",
      },
      nineRouterDiscover: { reachable: true, models },
    });
    render(<ProviderRoutingTab />);
    const nineRouterHeading = await screen.findByRole("heading", {
      name: /^9router/i,
    });
    const nineRouterSection = nineRouterHeading.closest(
      "div.rounded-lg.border",
    )!;
    fireEvent.click(
      within(nineRouterSection as HTMLElement).getByRole("button", {
        name: /detectar/i,
      }),
    );
    await waitFor(() => screen.getByText("cc/claude-opus-4-7"));

    const searchInput = within(
      nineRouterSection as HTMLElement,
    ).getByPlaceholderText(/filtrar modelos/i);
    fireEvent.change(searchInput, { target: { value: "modelo-inexistente" } });

    await waitFor(() => {
      expect(
        screen.getByText(/nenhum modelo detectado bate com a busca/i),
      ).toBeTruthy();
      expect(screen.queryByText("cc/claude-opus-4-7")).toBeNull();
    });
  });

  it("proxy inacessível na descoberta exibe aviso, sem crashar", async () => {
    mockFetch({
      nineRouterStatus: {
        configured: true,
        base_url: "http://localhost:20128/v1",
        masked: "9r-•••cdef",
      },
      nineRouterDiscover: { reachable: false, models: [] },
    });
    render(<ProviderRoutingTab />);
    const nineRouterHeading = await screen.findByRole("heading", {
      name: /^9router/i,
    });
    const nineRouterSection = nineRouterHeading.closest(
      "div.rounded-lg.border",
    )!;
    fireEvent.click(
      within(nineRouterSection as HTMLElement).getByRole("button", {
        name: /detectar/i,
      }),
    );
    await waitFor(() => {
      expect(
        screen.getByText(/n[ãa]o consegui alcan[çc]ar o 9router/i),
      ).toBeTruthy();
    });
  });

  it("desconecta a configuração", async () => {
    mockFetch({
      nineRouterStatus: {
        configured: true,
        base_url: "http://localhost:20128/v1",
        masked: "9r-•••cdef",
      },
    });
    render(<ProviderRoutingTab />);
    await waitFor(() => screen.getByText(/9r-•••cdef/));

    fireEvent.click(screen.getByRole("button", { name: /desconectar/i }));

    await waitFor(() => {
      expect(screen.getByPlaceholderText(/localhost:20128/i)).toBeTruthy();
    });
  });
});

describe("LlamaCppSection", () => {
  beforeEach(() => {
    overwriteGetLocale(() => "pt");
  });

  it("mostra endpoint e chave mascarada após salvar a configuração", async () => {
    mockFetch({});
    render(<ProviderRoutingTab />);
    const card = screen
      .getByRole("heading", { name: /llama\.cpp/i })
      .closest(".rounded-lg.border") as HTMLElement;
    fireEvent.change(
      await within(card).findByLabelText(/chave opcional llama\.cpp/i),
      { target: { value: "bearer-secret" } },
    );
    fireEvent.click(
      within(card).getByRole("button", { name: /salvar configuração/i }),
    );
    await waitFor(() =>
      expect(global.fetch).toHaveBeenCalledWith(
        "/provider-routing/llamacpp/config",
        expect.objectContaining({ method: "POST" }),
      ),
    );
    await waitFor(() => {
      expect(within(card).getByText(/127\.0\.0\.1:8080\/v1/)).toBeTruthy();
      expect(within(card).getByText(/bear•••cret/)).toBeTruthy();
      expect(
        within(card).queryByLabelText(/chave opcional llama\.cpp/i),
      ).not.toBeInTheDocument();
    });
  });

  it("mantém o formulário quando o runtime gerenciado usa só o endpoint padrão", async () => {
    mockFetch({
      llamacppStatus: {
        configured: true,
        config_saved: false,
        base_url: "http://127.0.0.1:8080/v1",
        model: "",
        masked: "",
        mode: "managed",
      },
    });
    render(<ProviderRoutingTab />);
    const card = screen
      .getByRole("heading", { name: /llama\.cpp/i })
      .closest(".rounded-lg.border") as HTMLElement;

    expect(
      await within(card).findByLabelText(/chave opcional llama\.cpp/i),
    ).toBeTruthy();
  });

  it("remove a configuração salva sem remover o runtime gerenciado", async () => {
    mockFetch({
      llamacppStatus: {
        configured: true,
        config_saved: true,
        base_url: "http://127.0.0.1:8080/v1",
        model: "",
        masked: "bear•••cret",
        mode: "external",
      },
    });
    render(<ProviderRoutingTab />);
    const card = screen
      .getByRole("heading", { name: /llama\.cpp/i })
      .closest(".rounded-lg.border") as HTMLElement;
    fireEvent.click(
      await within(card).findByRole("button", { name: /desconectar/i }),
    );
    await waitFor(() =>
      expect(
        within(card).getByLabelText(/chave opcional llama\.cpp/i),
      ).toBeTruthy(),
    );
    expect(global.fetch).toHaveBeenCalledWith(
      "/provider-routing/llamacpp/config",
      expect.objectContaining({ method: "DELETE" }),
    );
  });

  it("permite registrar um modelo detectado e mostra a lista registrada", async () => {
    mockFetch({
      llamacppModels: {
        reachable: true,
        models: [{ id: "qwen-local", name: "gemma-3-1b-it-Q4_K_M.gguf" }],
      },
      llamacppRegistered: [],
    });

    render(<ProviderRoutingTab />);

    const llamaCard = screen
      .getByRole("heading", { name: /llama\.cpp/i })
      .closest(".rounded-lg.border");
    expect(llamaCard).not.toBeNull();
    fireEvent.click(
      within(llamaCard as HTMLElement).getByRole("button", {
        name: /detectar modelos/i,
      }),
    );
    expect(
      await within(llamaCard as HTMLElement).findByText(
        "gemma-3-1b-it-Q4_K_M.gguf",
      ),
    ).toBeTruthy();
    fireEvent.click(await screen.findByRole("button", { name: /registrar/i }));

    await waitFor(() =>
      expect(global.fetch).toHaveBeenCalledWith(
        "/provider-routing/llamacpp/registered",
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({ tag: "qwen-local" }),
        }),
      ),
    );
    expect(screen.getAllByText("Modelos registrados").length).toBeGreaterThan(
      0,
    );
  });

  it("avisa o seletor ao remover o modelo llama.cpp selecionado", async () => {
    mockFetch({
      llamacppModels: {
        reachable: true,
        models: [{ id: "qwen3.5-0.8b-q4_0.gguf", name: "Qwen 3.5 0.8B" }],
      },
      llamacppRegistered: [
        { id: "registered-qwen", tag: "qwen3.5-0.8b-q4_0.gguf" },
      ],
    });
    const dispatchSpy = vi.spyOn(window, "dispatchEvent");

    render(<ProviderRoutingTab />);
    const llamaCard = screen
      .getByRole("heading", { name: /llama\.cpp/i })
      .closest(".rounded-lg.border");
    expect(llamaCard).not.toBeNull();
    fireEvent.click(
      within(llamaCard as HTMLElement).getByRole("button", {
        name: /detectar modelos/i,
      }),
    );
    const removeButton = await within(llamaCard as HTMLElement).findByRole(
      "button",
      { name: "Remover qwen3.5-0.8b-q4_0.gguf" },
    );

    fireEvent.click(removeButton);

    await waitFor(() => {
      expect(dispatchSpy).toHaveBeenCalledWith(
        expect.objectContaining({ type: APP_EVENTS.registeredModelsUpdated }),
      );
    });
    dispatchSpy.mockRestore();
  });

  it("exibe os cartões na ordem definida para o roteamento", async () => {
    mockFetch({});
    render(<ProviderRoutingTab />);
    await act(async () => {
      await new Promise((resolve) => window.setTimeout(resolve, 20));
    });

    const headings = screen.getAllByRole("heading", { level: 3 });
    const titles = headings.map((heading) => heading.textContent);
    expect(titles).toEqual([
      "Capacidades para modelos locais",
      "llama.cpp",
      "Ollama (modelos locais)",
      "Docker Model Runner",
      "Catálogo Hugging Face",
      "OpenRouter (multi-provider)",
      "9Router (proxy local)",
    ]);
  });
});

describe("ProviderRoutingTab — 9Router / OmniRoute", () => {
  beforeEach(() => {
    overwriteGetLocale(() => "pt");
  });

  const models = Array.from({ length: 9 }, (_, index) => ({
    id: `claude/modelo-${index}`,
    name: `modelo-${index}`,
    provider: "claude",
  }));

  async function detectar() {
    mockFetch({
      nineRouterStatus: {
        configured: true,
        base_url: "http://localhost:20128/api/v1",
        masked: "sk-...84f8",
      },
      nineRouterDiscover: { reachable: true, models },
    });
    render(<ProviderRoutingTab />);
    const card = (
      await screen.findByRole("heading", { name: /9router/i })
    ).closest(".rounded-lg.border") as HTMLElement;
    // O botão só aparece depois que o status do roteador carrega.
    fireEvent.click(
      await within(card).findByRole("button", { name: /detectar/i }),
    );
    await waitFor(() => within(card).getByText("claude/modelo-0"));
    return card;
  }

  it("a lista detectada rola dentro da própria seção", async () => {
    const card = await detectar();

    const list = within(card)
      .getByText("claude/modelo-0")
      .closest(".overflow-y-auto");
    expect(list).not.toBeNull();
    expect(list).toHaveClass("max-h-[26rem]");
    expect(
      within(list as HTMLElement).getAllByText(/^claude\/modelo-/),
    ).toHaveLength(9);
  });

  it("mostra o provider de origem de cada modelo", async () => {
    const card = await detectar();

    expect(within(card).getAllByText("claude")).toHaveLength(9);
  });
});
