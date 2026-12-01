// @vitest-environment jsdom

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { ChatTransferTab } from "../chat-transfer-tab";
import { m } from "@/lib/paraglide/messages";
import type { ImportResult, TransferSession } from "@/lib/api/chat-transfer";

const api = vi.hoisted(() => ({
  listTransferSessions: vi.fn(),
  importSessions: vi.fn(),
  uploadTranscript: vi.fn(),
  downloadThreadExport: vi.fn(),
}));
vi.mock("@/lib/api/chat-transfer", () => api);
vi.mock("@/lib/queries/threads", () => ({
  threadsQueryKey: () => ["threads", 50],
  useThreadsQuery: () => ({
    data: [{ thread_id: "t1", metadata: { title: "Meu chat" } }],
  }),
}));

const session: TransferSession = {
  source: "codex",
  session_id: "s1",
  title: "Rodar testes",
  cwd: "/p",
  updated_at: "2026-11-02",
  imported: false,
};

function show() {
  const client = new QueryClient();
  render(
    <QueryClientProvider client={client}>
      <ChatTransferTab />
    </QueryClientProvider>,
  );
}

describe("ChatTransferTab", () => {
  beforeEach(() => {
    vi.resetAllMocks();
  });
  afterEach(cleanup);

  it("importa as sessões selecionadas", async () => {
    api.listTransferSessions.mockResolvedValue([
      session,
      { ...session, session_id: "s2", title: "Antiga", imported: true },
    ]);
    api.importSessions.mockResolvedValue([
      { ...session, status: "imported", thread_id: "t", error: "" },
    ]);
    show();

    fireEvent.click(
      await screen.findByRole("checkbox", { name: /Rodar testes/ }),
    );
    await waitFor(() =>
      expect(
        screen.getByRole("button", {
          name: m.chat_transfer_import({ count: 1 }),
        }),
      ).not.toBeDisabled(),
    );
    fireEvent.click(
      screen.getByRole("button", {
        name: m.chat_transfer_import({ count: 1 }),
      }),
    );

    await waitFor(() => expect(api.importSessions).toHaveBeenCalled());
    await waitFor(() =>
      expect(api.listTransferSessions).toHaveBeenCalledTimes(2),
    );
    expect(api.importSessions.mock.calls[0]?.[0]).toEqual([session]);
    expect(
      screen.getByRole<HTMLInputElement>("checkbox", { name: /Antiga/ })
        .disabled,
    ).toBe(true);
  });

  it("mostra progresso enquanto a importação assíncrona está em andamento", async () => {
    let resolveImport!: (value: ImportResult[]) => void;
    api.listTransferSessions.mockResolvedValue([session]);
    api.importSessions.mockReturnValue(
      new Promise((resolve) => {
        resolveImport = resolve;
      }),
    );
    show();

    fireEvent.click(
      await screen.findByRole("checkbox", { name: /Rodar testes/ }),
    );
    fireEvent.click(
      screen.getByRole("button", {
        name: m.chat_transfer_import({ count: 1 }),
      }),
    );

    await waitFor(() => expect(screen.getByRole("status")).toBeInTheDocument());
    expect(screen.getByRole("status")).toHaveTextContent(
      m.chat_transfer_importing({ done: 0, total: 1 }),
    );
    expect(screen.getByRole("status")).toHaveTextContent("1%");
    expect(screen.getByRole("progressbar")).toHaveAttribute(
      "aria-valuenow",
      "1",
    );
    expect(
      screen.getByRole<HTMLButtonElement>("button", {
        name: m.chat_transfer_import({ count: 1 }),
      }).disabled,
    ).toBe(true);

    resolveImport([
      { ...session, status: "imported", thread_id: "t", error: "" },
    ]);
    await waitFor(() => expect(screen.queryByRole("status")).toBeNull());
  });

  it("avança a porcentagem real entre duas sessões", async () => {
    const second = { ...session, session_id: "s2", title: "Segunda" };
    let resolveFirst!: (value: ImportResult[]) => void;
    let resolveSecond!: (value: ImportResult[]) => void;
    api.listTransferSessions.mockResolvedValue([session, second]);
    api.importSessions
      .mockReturnValueOnce(
        new Promise<ImportResult[]>((resolve) => {
          resolveFirst = resolve;
        }),
      )
      .mockReturnValueOnce(
        new Promise<ImportResult[]>((resolve) => {
          resolveSecond = resolve;
        }),
      );
    show();

    fireEvent.click(
      await screen.findByRole("checkbox", { name: /Rodar testes/ }),
    );
    fireEvent.click(await screen.findByRole("checkbox", { name: /Segunda/ }));
    fireEvent.click(
      screen.getByRole("button", {
        name: m.chat_transfer_import({ count: 2 }),
      }),
    );

    await waitFor(() =>
      expect(screen.getByRole("progressbar")).toHaveAttribute(
        "aria-valuenow",
        "1",
      ),
    );
    resolveFirst([
      { ...session, status: "imported", thread_id: "t1", error: "" },
    ]);
    await waitFor(() =>
      expect(screen.getByRole("progressbar")).toHaveAttribute(
        "aria-valuenow",
        "50",
      ),
    );
    resolveSecond([
      { ...second, status: "imported", thread_id: "t2", error: "" },
    ]);
    await waitFor(() => expect(screen.queryByRole("status")).toBeNull());
  });

  it("exibe erro e encerra o progresso quando a importação falha", async () => {
    api.listTransferSessions.mockResolvedValue([session]);
    api.importSessions.mockRejectedValue(new Error("falha no import"));
    show();
    fireEvent.click(
      await screen.findByRole("checkbox", { name: /Rodar testes/ }),
    );
    fireEvent.click(
      screen.getByRole("button", {
        name: m.chat_transfer_import({ count: 1 }),
      }),
    );
    expect(await screen.findByText("falha no import")).toBeInTheDocument();
    expect(screen.queryByRole("progressbar")).toBeNull();
  });

  it("exporta a conversa escolhida no formato pedido", async () => {
    api.listTransferSessions.mockResolvedValue([]);
    api.downloadThreadExport.mockResolvedValue(undefined);
    show();

    fireEvent.change(
      screen.getByRole("combobox", { name: m.chat_transfer_export_thread() }),
      { target: { value: "t1" } },
    );
    fireEvent.change(
      screen.getByRole("combobox", { name: m.chat_transfer_export_format() }),
      { target: { value: "codex" } },
    );
    fireEvent.click(
      screen.getByRole("button", { name: m.chat_transfer_export_button() }),
    );

    await waitFor(() =>
      expect(api.downloadThreadExport).toHaveBeenCalledWith("t1", "codex"),
    );
  });

  it("mostra a recusa do servidor", async () => {
    api.listTransferSessions.mockRejectedValue(new Error("Requer role admin"));
    show();

    expect(await screen.findByText("Requer role admin")).toBeTruthy();
  });
});
