// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { BackupStep } from "../backup-step";

vi.mock("@/components/files/file-manager-dialog", () => ({
  FileManagerDialog: ({
    open,
    onSelect,
    onOpenChange,
  }: {
    open: boolean;
    onSelect: (path: string) => void;
    onOpenChange: (open: boolean) => void;
  }) =>
    open ? (
      <div role="dialog">
        <button
          onClick={() => {
            onSelect("/backup.zip");
            onOpenChange(false);
          }}
        >
          Choose
        </button>
        <button onClick={() => onOpenChange(false)}>Cancel</button>
      </div>
    ) : null,
}));

const inspect = vi.fn();
const restore = vi.fn();
beforeEach(() => {
  vi.stubGlobal("vectora", undefined);
  Object.defineProperty(window, "vectora", {
    configurable: true,
    value: { backupInspect: inspect, backupRestore: restore },
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({
      ok: true,
      json: async () => ({
        protocol_version: "1",
        backend: "python",
        capabilities: [
          {
            id: "storage.backup",
            implemented: true,
            installed: true,
            configured: true,
            authorized: true,
          },
        ],
      }),
    })),
  );
});
afterEach(() => {
  cleanup();
  Reflect.deleteProperty(window, "vectora");
  vi.unstubAllGlobals();
  vi.resetAllMocks();
});

describe("BackupStep", () => {
  it("só abre o seletor após a ação explícita e cancelar não inspeciona", async () => {
    render(<BackupStep />);
    const button = await screen.findByRole("button", {
      name: /select backup|selecionar backup|seleccionar copia/i,
    });
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(inspect).not.toHaveBeenCalled();
    fireEvent.click(button);
    fireEvent.click(screen.getByText("Cancel"));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(inspect).not.toHaveBeenCalled();
  });
  it("valida antes de restaurar e exclui o banco de identidade", async () => {
    inspect.mockResolvedValue({
      compatible: true,
      storage_mode: "lite",
      size_bytes: 10,
      categories: { database: 1, memories: 2 },
    });
    restore.mockResolvedValue({
      results: { memories: { status: "restored", count: 2 } },
    });
    render(<BackupStep />);
    fireEvent.click(
      await screen.findByRole("button", {
        name: /select backup|selecionar backup|seleccionar copia/i,
      }),
    );
    fireEvent.click(screen.getByText("Choose"));
    await waitFor(() => expect(inspect).toHaveBeenCalledWith("/backup.zip"));
    fireEvent.click(
      await screen.findByRole("button", {
        name: /restore selected|restaurar selecionados|restaurar seleccionados/i,
      }),
    );
    await waitFor(() => expect(restore).toHaveBeenCalledWith(["memories"]));
  });
  it("não oferece o seletor quando o backend não suporta backup", async () => {
    vi.mocked(fetch).mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        protocol_version: "1",
        backend: "rust",
        capabilities: [],
      }),
    } as Response);
    render(<BackupStep />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(screen.queryByRole("button")).toBeNull();
  });
  it("mantém a prévia quando a restauração falha", async () => {
    inspect.mockResolvedValue({
      compatible: true,
      storage_mode: "lite",
      size_bytes: 10,
      categories: { memories: 2 },
    });
    restore.mockRejectedValue(new Error("failed"));
    render(<BackupStep />);
    fireEvent.click(
      await screen.findByRole("button", {
        name: /select backup|selecionar backup|seleccionar copia/i,
      }),
    );
    fireEvent.click(screen.getByText("Choose"));
    fireEvent.click(
      await screen.findByRole("button", {
        name: /restore selected|restaurar selecionados|restaurar seleccionados/i,
      }),
    );
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.getByRole("checkbox")).toBeTruthy();
  });
  it("permite tentar novamente quando a inspeção falha", async () => {
    inspect.mockRejectedValue(new Error("invalid"));
    render(<BackupStep />);
    fireEvent.click(
      await screen.findByRole("button", {
        name: /select backup|selecionar backup|seleccionar copia/i,
      }),
    );
    fireEvent.click(screen.getByText("Choose"));
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(restore).not.toHaveBeenCalled();
  });

  it.each([
    { configured: true, authorized: false },
    { configured: null, authorized: true },
    { configured: false, authorized: true },
  ])(
    "omite a etapa sem capability configurada e autorizada: %j",
    async ({ configured, authorized }) => {
      vi.mocked(fetch).mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          protocol_version: "1",
          backend: "python",
          capabilities: [
            {
              id: "storage.backup",
              implemented: true,
              installed: true,
              configured,
              authorized,
            },
          ],
        }),
      } as Response);
      const { container } = render(<BackupStep />);
      await waitFor(() => expect(fetch).toHaveBeenCalled());
      expect(container).toBeEmptyDOMElement();
      expect(screen.queryByRole("button")).toBeNull();
    },
  );

  it("explica quando o backup só contém o banco não restaurável", async () => {
    inspect.mockResolvedValue({
      compatible: true,
      storage_mode: "lite",
      version: 1,
      app_version: "0.1.28",
      size_bytes: 2048,
      categories: { database: 1 },
    });
    render(<BackupStep />);
    fireEvent.click(
      await screen.findByRole("button", {
        name: /select backup|selecionar backup|seleccionar copia/i,
      }),
    );
    fireEvent.click(screen.getByText("Choose"));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      /no restorable data|nenhum dado restaurável|ningún dato restaurable/i,
    );
    expect(restore).not.toHaveBeenCalled();
  });

  it("mostra metadados da prévia e não permite restaurar duas vezes", async () => {
    inspect.mockResolvedValue({
      compatible: true,
      storage_mode: "lite",
      version: 1,
      app_version: "0.1.28",
      size_bytes: 2048,
      categories: { memories: 2 },
    });
    restore.mockResolvedValue({
      compatible: true,
      storage_mode: "lite",
      version: 1,
      app_version: "0.1.28",
      size_bytes: 2048,
      categories: { memories: 2 },
      results: { memories: { status: "restored", count: 2 } },
    });
    render(<BackupStep />);
    fireEvent.click(
      await screen.findByRole("button", {
        name: /select backup|selecionar backup|seleccionar copia/i,
      }),
    );
    fireEvent.click(screen.getByText("Choose"));
    expect(await screen.findByText(/0\.1\.28/)).toBeInTheDocument();
    expect(screen.getByText(/2\s*(KB|KiB)/i)).toBeInTheDocument();
    fireEvent.click(
      screen.getByRole("button", {
        name: /restore selected|restaurar selecionados|restaurar seleccionados/i,
      }),
    );
    expect(await screen.findByRole("status")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", {
        name: /select backup|selecionar backup|seleccionar copia/i,
      }),
    ).toBeNull();
    expect(restore).toHaveBeenCalledTimes(1);
  });
});
