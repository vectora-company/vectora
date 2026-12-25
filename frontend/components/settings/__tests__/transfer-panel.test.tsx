// @vitest-environment jsdom
import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { TransferPanel } from "../transfer-panel";

vi.mock("@/lib/paraglide/messages", () => ({
  m: new Proxy({}, { get: (_target, key) => () => String(key) }),
}));
vi.mock("@/lib/stores/settings-store", () => ({ hydrateFromBackend: vi.fn() }));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(window, "vectora");
});

describe("TransferPanel", () => {
  it("não oferece operações sem autorização", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({
        ok: true,
        json: async () => ({ capabilities: [] }),
      })),
    );
    const { container } = render(<TransferPanel kind="config" />);
    await waitFor(() => expect(fetch).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it.each([
    { implemented: false, installed: true, configured: true, authorized: true },
    { implemented: true, installed: false, configured: true, authorized: true },
    { implemented: true, installed: true, configured: false, authorized: true },
    { implemented: true, installed: true, configured: true, authorized: false },
  ])("oculta a operação quando um estado está indisponível", async (state) => {
    const fetchMock = vi.fn(async () => ({
      ok: true,
      json: async () => ({
        capabilities: [{ id: "transfer.config.import", ...state }],
      }),
    }));
    vi.stubGlobal("fetch", fetchMock);
    const { container } = render(<TransferPanel kind="config" importOnly />);
    await waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("só abre o seletor ao clicar e aplica apenas campos selecionados", async () => {
    const transferFile = vi.fn(async () => "ZmlsZQ==");
    Object.defineProperty(window, "vectora", {
      configurable: true,
      value: { transferFile },
    });
    const fetchMock = vi.fn(async (url: string) => ({
      ok: true,
      json: async () =>
        url === "/protocol/capabilities"
          ? {
              capabilities: [
                {
                  id: "transfer.config.import",
                  implemented: true,
                  installed: true,
                  configured: true,
                  authorized: true,
                },
              ],
            }
          : url.endsWith("/inspect")
            ? {
                payload: { theme: "dark", language: "pt" },
                current: { theme: "light" },
              }
            : { config: { theme: "dark" } },
    }));
    vi.stubGlobal("fetch", fetchMock);
    render(<TransferPanel kind="config" importOnly />);
    const button = await screen.findByRole("button", {
      name: "transfer_import",
    });
    expect(transferFile).not.toHaveBeenCalled();
    fireEvent.click(button);
    expect(transferFile).toHaveBeenCalledWith("read", "config");
    const checks = await screen.findAllByRole("checkbox");
    fireEvent.click(checks[0]!);
    fireEvent.click(screen.getByRole("button", { name: "transfer_apply" }));
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        "/settings/transfer/config/apply",
        expect.objectContaining({
          body: expect.stringContaining('"selected":["theme"]'),
        }),
      ),
    );
  });
});
