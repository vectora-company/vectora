// @vitest-environment jsdom
/** Conteúdo textual e RAG aparecem na mesma experiência de memória. */
import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import {
  render,
  screen,
  waitFor,
  cleanup,
  fireEvent,
  within,
} from "@testing-library/react";
import { MemoryTab } from "../memory-tab";
import { answerConfirm } from "@/components/ui/__tests__/answer-confirm";

function bucketsFetchMock(
  buckets: {
    id: string;
    name: string;
    description_md: string;
    source_path: string | null;
    created_at: string;
    active: boolean;
  }[],
) {
  return vi.fn(async (url: string, init?: RequestInit) => {
    if (String(url).startsWith("/memory?")) {
      return new Response(JSON.stringify({ total: 0, memories: [] }));
    }
    if (String(url) === "/workspaces/ws-1/rag/buckets") {
      return new Response(JSON.stringify(buckets));
    }
    if (
      String(url).startsWith("/workspaces/ws-1/rag/buckets/") &&
      init?.method === "PATCH"
    ) {
      return new Response(JSON.stringify({ active: true }));
    }
    if (
      String(url).startsWith("/workspaces/ws-1/rag/buckets/") &&
      init?.method === "DELETE"
    ) {
      return new Response(JSON.stringify({ ok: true }));
    }
    throw new Error(`unmocked fetch: ${url}`);
  });
}

vi.mock("@/lib/paraglide/messages", () => ({
  m: new Proxy(
    {},
    {
      get:
        (_t, prop) =>
        (...args: unknown[]) => {
          const params = args[0] as Record<string, unknown> | undefined;
          return params
            ? `${String(prop)}(${JSON.stringify(params)})`
            : String(prop);
        },
    },
  ),
}));

// O painel de memórias salvas resolve a contagem pelo `mDyn`.
vi.mock("@/lib/i18n-dyn", () => ({ mDyn: (key: string) => key }));

const mockMessages = vi.fn();
vi.mock("@/lib/hooks/chat/use-thread-messages", () => ({
  useThreadMessages: (threadId: string) => [mockMessages(threadId), vi.fn()],
}));

vi.mock("@/lib/stores/workspaces-store", () => {
  const state = { getActive: () => ({ id: "ws-1" }) };
  const useWorkspacesStore = (sel: (s: typeof state) => unknown) => sel(state);
  useWorkspacesStore.getState = () => state;
  return { useWorkspacesStore };
});

vi.mock("@/lib/stores/rag-jobs-store", () => ({
  useRagJobsStore: (
    sel: (s: {
      jobs: Record<string, never>;
      load: () => Promise<void>;
    }) => unknown,
  ) => sel({ jobs: {}, load: async () => {} }),
}));

vi.mock("@/components/workbench/rag-settings-panel", () => ({
  useRagSettings: () => ({
    open: false,
    toggle: vi.fn(),
    close: vi.fn(),
    settings: {},
    collections: [],
    patch: vi.fn(),
    loadCollections: vi.fn(),
    deleteCollection: vi.fn(),
  }),
  RagSettingsButton: () => <div data-testid="rag-settings-btn-stub" />,
  RagSettingsSlidePanel: () => <div data-testid="rag-settings-panel-stub" />,
}));

beforeEach(() => {
  mockMessages.mockReturnValue([]);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("MemoryTab — memórias salvas", () => {
  it("lista as memórias que o agente salvou sobre a pessoa, na própria aba", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.startsWith("/memory?")) {
          return new Response(
            JSON.stringify({
              total: 1,
              memories: [
                {
                  key: "preferencia_idioma",
                  content: "Prefere respostas em português",
                  updated_at: null,
                },
              ],
            }),
          );
        }
        return new Response(JSON.stringify({ collections: [] }));
      }),
    );

    render(<MemoryTab threadId="t1" />);

    const section = await screen.findByTestId("saved-memory-content");
    expect(
      await within(section).findByText("Prefere respostas em português"),
    ).toBeInTheDocument();
    expect(
      within(section).getByRole("heading", {
        name: "workbench_memory_content_title",
      }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "settings_category_memoria" }),
    ).toBeNull();
    expect(screen.getAllByTestId("saved-memory-content")).toHaveLength(1);
  });

  it("adicionar e limpar ficam juntos, numa linha abaixo do resumo", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        if (String(input).startsWith("/memory?"))
          return new Response(
            JSON.stringify({
              total: 1,
              memories: [{ key: "k", content: "c", updated_at: null }],
            }),
          );
        return new Response(JSON.stringify({ collections: [] }));
      }),
    );

    render(<MemoryTab threadId="t1" />);

    const actions = await screen.findByTestId("memory-actions");
    expect(actions.querySelectorAll("button")).toHaveLength(2);
  });
});

describe("MemoryTab", () => {
  it("mostra um único estado vazio quando memória e RAG não têm conteúdo", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (String(url).startsWith("/memory?")) {
          return new Response(JSON.stringify({ total: 0, memories: [] }));
        }
        if (String(url).includes("/rag/buckets")) {
          return new Response(JSON.stringify([]));
        }
        throw new Error(`unmocked fetch: ${url}`);
      }),
    );

    render(<MemoryTab threadId="t1" />);

    await waitFor(() =>
      expect(
        screen.getAllByText("workbench_memory_content_empty"),
      ).toHaveLength(1),
    );
  });

  it("mantém os buckets existentes na mesma seção do conteúdo salvo", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (String(url).startsWith("/memory?")) {
          return new Response(JSON.stringify({ total: 0, memories: [] }));
        }
        if (String(url).includes("/rag/buckets")) {
          return new Response(
            JSON.stringify([
              {
                id: "b1",
                name: "Docs indexados",
                description_md: "",
                source_path: "/docs",
                created_at: "2026-01-01T00:00:00Z",
                active: true,
              },
            ]),
          );
        }
        throw new Error(`unmocked fetch: ${url}`);
      }),
    );

    render(<MemoryTab threadId="t1" />);

    expect(await screen.findByText("Docs indexados")).toBeInTheDocument();
    expect(screen.queryByText("workbench_memory_content_empty")).toBeNull();
  });

  it("carrega a lista de memórias e buckets do workspace ativo", async () => {
    const fetchMock = vi.fn(async (url: string) => {
      if (String(url).startsWith("/memory?")) {
        return new Response(JSON.stringify({ total: 0, memories: [] }));
      }
      if (String(url).includes("/rag/buckets")) {
        return new Response(JSON.stringify([]));
      }
      throw new Error(`unmocked fetch: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<MemoryTab threadId="t1" />);

    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some((call) =>
          String(call[0]).includes("workspace_id=ws-1"),
        ),
      ).toBe(true);
      expect(
        fetchMock.mock.calls.some(
          (call) => String(call[0]) === "/workspaces/ws-1/rag/buckets",
        ),
      ).toBe(true);
    });
  });

  it("não mostra vazio quando falha o carregamento de uma fonte", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (String(url).startsWith("/memory?")) {
          throw new Error("network down");
        }
        if (String(url).includes("/rag/buckets")) {
          return new Response(JSON.stringify([]));
        }
        throw new Error(`unmocked fetch: ${url}`);
      }),
    );

    render(<MemoryTab threadId="t1" />);

    await waitFor(() =>
      expect(
        screen.getByPlaceholderText("workbench_memory_search_placeholder"),
      ).toBeInTheDocument(),
    );
    expect(screen.queryByText("workbench_memory_content_empty")).toBeNull();
  });

  it("mostra citações RAG efetivamente recuperadas na conversa", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (String(url).startsWith("/memory?")) {
          return new Response(JSON.stringify({ total: 0, memories: [] }));
        }
        if (String(url).includes("/rag/buckets")) {
          return new Response(JSON.stringify([]));
        }
        throw new Error(`unmocked fetch: ${url}`);
      }),
    );
    mockMessages.mockReturnValue([
      {
        id: "m1",
        role: "assistant",
        content: "resposta",
        ragCitations: [
          { source: "doc.md", chunk: "trecho recuperado", index: 1 },
        ],
      },
    ]);

    render(<MemoryTab threadId="t1" />);

    expect(await screen.findByText("doc.md")).toBeInTheDocument();
    expect(screen.queryByText("workbench_memory_content_empty")).toBeNull();
  });

  it("busca fatos e chunks RAG pela mesma consulta", async () => {
    const fetchMock = vi.fn(async (url: string) => {
      if (String(url).startsWith("/memory?")) {
        return new Response(JSON.stringify({ total: 0, memories: [] }));
      }
      if (String(url).includes("/rag/buckets")) {
        return new Response(JSON.stringify([]));
      }
      if (String(url).includes("/memory/search")) {
        return new Response(
          JSON.stringify({
            hits: [
              {
                type: "fact",
                id: "f1",
                title: "Preferência",
                snippet: "texto",
              },
              {
                type: "document",
                id: "d1",
                title: "Guia",
                snippet: "chunk RAG",
              },
            ],
          }),
        );
      }
      throw new Error(`unmocked fetch: ${url}`);
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<MemoryTab threadId="t1" />);
    fireEvent.change(
      screen.getByPlaceholderText("workbench_memory_search_placeholder"),
      { target: { value: "auth" } },
    );

    expect(await screen.findByText("Preferência")).toBeInTheDocument();
    expect(await screen.findByText("Guia")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Preferência/ }));
    fireEvent.click(screen.getByRole("button", { name: /Guia/ }));
    expect(screen.getByText("chunk RAG")).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some((call) =>
        String(call[0]).includes("/memory/search?q=auth"),
      ),
    ).toBe(true);
  });

  it("mostra nenhum resultado quando as duas fontes não encontram conteúdo", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (String(url).startsWith("/memory?")) {
          return new Response(JSON.stringify({ total: 0, memories: [] }));
        }
        if (String(url).includes("/rag/buckets")) {
          return new Response(JSON.stringify([]));
        }
        if (String(url).includes("/memory/search")) {
          return new Response(JSON.stringify({ hits: [] }));
        }
        throw new Error(`unmocked fetch: ${url}`);
      }),
    );

    render(<MemoryTab threadId="t1" />);
    fireEvent.change(
      screen.getByPlaceholderText("workbench_memory_search_placeholder"),
      { target: { value: "missing" } },
    );

    expect(
      await screen.findByText("workbench_memory_search_no_results"),
    ).toBeInTheDocument();
  });

  describe("painel de buckets", () => {
    it("lista os buckets do workspace ativo", async () => {
      vi.stubGlobal(
        "fetch",
        bucketsFetchMock([
          {
            id: "b1",
            name: "Docs internos",
            description_md: "",
            source_path: "/x/docs",
            created_at: "2026-01-01T00:00:00Z",
            active: true,
          },
        ]),
      );

      render(<MemoryTab threadId="t1" />);

      await waitFor(() =>
        expect(screen.getByText("Docs internos")).toBeInTheDocument(),
      );
      expect(screen.getByText("/x/docs")).toBeInTheDocument();
    });

    it("erro/borda: workspace sem buckets mostra o estado vazio do painel", async () => {
      vi.stubGlobal("fetch", bucketsFetchMock([]));

      render(<MemoryTab threadId="t1" />);

      await waitFor(() =>
        expect(
          screen.getByText("workbench_memory_content_empty"),
        ).toBeInTheDocument(),
      );
    });

    it("alternar o switch de um bucket chama PATCH com o novo estado", async () => {
      const fetchMock = bucketsFetchMock([
        {
          id: "b1",
          name: "Docs internos",
          description_md: "",
          source_path: null,
          created_at: "2026-01-01T00:00:00Z",
          active: true,
        },
      ]);
      vi.stubGlobal("fetch", fetchMock);

      render(<MemoryTab threadId="t1" />);

      await waitFor(() =>
        expect(screen.getByText("Docs internos")).toBeInTheDocument(),
      );
      fireEvent.click(screen.getByRole("switch"));

      await waitFor(() => {
        const calls = fetchMock.mock.calls;
        expect(
          calls.some(
            (c) =>
              c[0] === "/workspaces/ws-1/rag/buckets/b1" &&
              (c[1] as RequestInit)?.method === "PATCH",
          ),
        ).toBe(true);
      });
    });

    it("remover um bucket pede confirmação e chama DELETE", async () => {
      const fetchMock = bucketsFetchMock([
        {
          id: "b1",
          name: "Docs internos",
          description_md: "",
          source_path: null,
          created_at: "2026-01-01T00:00:00Z",
          active: true,
        },
      ]);
      vi.stubGlobal("fetch", fetchMock);

      render(<MemoryTab threadId="t1" />);

      await waitFor(() =>
        expect(screen.getByText("Docs internos")).toBeInTheDocument(),
      );
      fireEvent.click(screen.getByLabelText("workbench_memory_buckets_remove"));
      await answerConfirm(true);

      await waitFor(() => {
        const calls = fetchMock.mock.calls;
        expect(
          calls.some(
            (c) =>
              c[0] === "/workspaces/ws-1/rag/buckets/b1" &&
              (c[1] as RequestInit)?.method === "DELETE",
          ),
        ).toBe(true);
      });
    });

    it("erro/borda: cancelar a confirmação não chama DELETE", async () => {
      const fetchMock = bucketsFetchMock([
        {
          id: "b1",
          name: "Docs internos",
          description_md: "",
          source_path: null,
          created_at: "2026-01-01T00:00:00Z",
          active: true,
        },
      ]);
      vi.stubGlobal("fetch", fetchMock);

      render(<MemoryTab threadId="t1" />);

      await waitFor(() =>
        expect(screen.getByText("Docs internos")).toBeInTheDocument(),
      );
      fireEvent.click(screen.getByLabelText("workbench_memory_buckets_remove"));
      await answerConfirm(false);

      const calls = fetchMock.mock.calls;
      expect(
        calls.some((c) => (c[1] as RequestInit)?.method === "DELETE"),
      ).toBe(false);
    });
  });
});

function unifiedFetchMock(hits: unknown[]) {
  return vi.fn(async (url: string) => {
    if (String(url).startsWith("/memory?")) {
      return new Response(JSON.stringify({ total: 0, memories: [] }));
    }
    if (String(url).includes("/memory/search")) {
      return new Response(JSON.stringify({ hits }));
    }
    if (String(url).includes("/rag/buckets")) {
      return new Response(JSON.stringify([]));
    }
    throw new Error(`unmocked fetch: ${url}`);
  });
}

describe("MemoryTab — busca conjunta de texto e RAG", () => {
  it("mostra memórias textuais e documentos indexados na mesma lista", async () => {
    vi.stubGlobal(
      "fetch",
      unifiedFetchMock([
        {
          type: "fact",
          id: "f1",
          title: "Preferência",
          snippet: "texto salvo",
        },
        {
          type: "document",
          id: "d1",
          title: "Guia",
          snippet: "trecho indexado",
        },
      ]),
    );

    render(<MemoryTab threadId="t1" />);
    fireEvent.change(
      screen.getByPlaceholderText("workbench_memory_search_placeholder"),
      { target: { value: "godot" } },
    );

    expect(await screen.findByText("Preferência")).toBeInTheDocument();
    expect(await screen.findByText("Guia")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Preferência/ }));
    fireEvent.click(screen.getByRole("button", { name: /Guia/ }));
    expect(screen.getByText("texto salvo")).toBeInTheDocument();
    expect(screen.getByText("trecho indexado")).toBeInTheDocument();
  });

  it("uma falha de rede na busca não derruba a Workbench", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (String(url).startsWith("/memory?")) {
          return new Response(JSON.stringify({ total: 0, memories: [] }));
        }
        if (String(url).includes("/rag/buckets")) {
          return new Response(JSON.stringify([]));
        }
        if (String(url).includes("/memory/search")) {
          throw new Error("network down");
        }
        throw new Error(`unmocked fetch: ${url}`);
      }),
    );

    render(<MemoryTab threadId="t1" />);
    fireEvent.change(
      screen.getByPlaceholderText("workbench_memory_search_placeholder"),
      { target: { value: "godot" } },
    );

    expect(
      await screen.findByText("workbench_memory_search_no_results"),
    ).toBeInTheDocument();
    expect(
      screen.getByPlaceholderText("workbench_memory_search_placeholder"),
    ).toBeInTheDocument();
  });
});
