// @vitest-environment jsdom
/**
 * Botões "Continuar com GitHub/Google": presença conforme provedores
 * configurados, abertura da URL de autorização, polling até entrar,
 * erros traduzidos e provedores indisponíveis sem quebrar a tela.
 * O backend/Services é simulado na fronteira `fetch`.
 */

import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import {
  render,
  screen,
  cleanup,
  fireEvent,
  waitFor,
  act,
} from "@testing-library/react";

import { OAuthButtons } from "../oauth-buttons";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const USER = {
  id: "u1",
  username: "bruno",
  email: "bruno@example.com",
  role: "root",
  name: "Bruno Exemplo",
  avatar_url: "https://example.com/avatar.png",
  created_at: "2026-12-24T00:00:00Z",
};

beforeEach(() => {
  vi.stubGlobal(
    "open",
    vi.fn(() => ({ opener: null, location: { href: "" }, close: vi.fn() })),
  );
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("OAuthButtons", () => {
  it("mostra GitHub e Google quando os provedores estão configurados", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() =>
        Promise.resolve(jsonResponse({ providers: ["github", "google"] })),
      ),
    );
    render(<OAuthButtons onSuccess={vi.fn()} />);
    expect(await screen.findByRole("button", { name: /github/i })).toBeTruthy();
    expect(screen.getByRole("button", { name: /google/i })).toBeTruthy();
  });

  it("provedores indisponíveis escondem os botões sem erro na tela", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.reject(new Error("network down"))),
    );
    const { container } = render(<OAuthButtons onSuccess={vi.fn()} />);
    await waitFor(() => expect(container.firstChild).toBeNull());
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("start abre a URL e o polling 202 -> 200 entra com o usuário", async () => {
    vi.useFakeTimers();
    const popup = { opener: null, location: { href: "" }, close: vi.fn() };
    vi.stubGlobal(
      "open",
      vi.fn(() => popup),
    );
    let resultCalls = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        const path = url.toString();
        if (path.includes("/providers")) {
          return Promise.resolve(jsonResponse({ providers: ["github"] }));
        }
        if (path.includes("/start")) {
          return Promise.resolve(
            jsonResponse({
              state: "state-1",
              authorizationUrl: "https://github.com/login/oauth/authorize?x=1",
              expiresIn: 300,
            }),
          );
        }
        resultCalls += 1;
        return Promise.resolve(
          resultCalls === 1
            ? jsonResponse({ status: "pending" }, 202)
            : jsonResponse({ provider: "github", user: USER }),
        );
      }),
    );
    const onSuccess = vi.fn();
    render(<OAuthButtons onSuccess={onSuccess} />);

    await act(async () => {});
    const button = screen.getByRole("button", { name: /github/i });
    fireEvent.click(button);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(popup.location.href).toBe(
      "https://github.com/login/oauth/authorize?x=1",
    );

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(onSuccess).not.toHaveBeenCalled();
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(onSuccess).toHaveBeenCalledWith(USER);
  });

  it("erro do fluxo aparece traduzido e o botão volta a ficar livre", async () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        const path = url.toString();
        if (path.includes("/providers")) {
          return Promise.resolve(jsonResponse({ providers: ["google"] }));
        }
        if (path.includes("/start")) {
          return Promise.resolve(
            jsonResponse({
              state: "state-1",
              authorizationUrl: "https://accounts.google.com/o/oauth2/v2/auth",
              expiresIn: 300,
            }),
          );
        }
        return Promise.resolve(
          jsonResponse({ error: "email_not_verified" }, 400),
        );
      }),
    );
    render(<OAuthButtons onSuccess={vi.fn()} />);

    await act(async () => {});
    const button = screen.getByRole("button", { name: /google/i });
    fireEvent.click(button);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(2000);
    });
    expect(
      screen.getByText(/not verified|não foi verificado|no está verificado/i),
    ).toBeTruthy();
    expect(
      (screen.getByRole("button", { name: /google/i }) as HTMLButtonElement)
        .disabled,
    ).toBe(false);
  });

  it("cancelar durante a espera libera a tela sem entrar", async () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        const path = url.toString();
        if (path.includes("/providers")) {
          return Promise.resolve(jsonResponse({ providers: ["github"] }));
        }
        if (path.includes("/start")) {
          return Promise.resolve(
            jsonResponse({
              state: "state-1",
              authorizationUrl: "https://github.com/login/oauth/authorize?x=1",
              expiresIn: 300,
            }),
          );
        }
        return Promise.resolve(jsonResponse({ status: "pending" }, 202));
      }),
    );
    const onSuccess = vi.fn();
    render(<OAuthButtons onSuccess={onSuccess} />);

    await act(async () => {});
    fireEvent.click(screen.getByRole("button", { name: /github/i }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
    fireEvent.click(screen.getByRole("button", { name: /cancel/i }));
    await act(async () => {
      await vi.advanceTimersByTimeAsync(10000);
    });
    expect(onSuccess).not.toHaveBeenCalled();
    expect(
      (screen.getByRole("button", { name: /github/i }) as HTMLButtonElement)
        .disabled,
    ).toBe(false);
  });
});
