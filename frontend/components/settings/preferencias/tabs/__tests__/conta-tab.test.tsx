// @vitest-environment jsdom
/**
 * ContaTab — Vectora identifica a conta por username, não por email (email é
 * opcional e fica vazio em modo local, sem conta — ver
 * backend/api/middleware/auth.py::_get_virtual_local_user). O bloco de
 * identidade deve mostrar username + badge de role, nunca email.
 */

import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, cleanup } from "@testing-library/react";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn() }),
}));
vi.mock("@/lib/paraglide/messages", () => ({
  m: new Proxy(
    {},
    {
      get:
        (_t, prop) =>
        (..._args: unknown[]) =>
          String(prop),
    },
  ),
}));

// Assinatura e Sobre têm testes próprios; aqui só interessa que a aba os inclui.
vi.mock("@/components/settings/billing-panel", () => ({
  BillingPanel: () => <div data-testid="billing-panel" />,
}));
vi.mock("@/components/settings/about-panel", () => ({
  AboutPanel: () => <div data-testid="about-panel" />,
}));

async function renderContaTab(user: {
  id: string;
  username?: string;
  email?: string;
  role: string;
  name?: string;
  avatar_url?: string;
}) {
  vi.doMock("@/lib/stores/auth-store", () => ({
    useAuthStore: (
      selector: (s: { user: typeof user; setUser: () => void }) => unknown,
    ) => selector({ user, setUser: vi.fn() }),
  }));
  const { ContaTab } = await import("../conta-tab");
  render(<ContaTab />);
}

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  vi.resetModules();
  vi.restoreAllMocks();
});

describe("ContaTab — identidade da conta", () => {
  it("mostra o username (não o email) e o badge de role correspondente", async () => {
    await renderContaTab({
      id: "local",
      username: "bruno",
      email: "bruno@example.com",
      role: "root",
      name: "Bruno",
    });

    expect(screen.getByText("bruno")).toBeInTheDocument();
    expect(screen.getByText("account_role_root")).toBeInTheDocument();
    expect(screen.queryByText("bruno@example.com")).not.toBeInTheDocument();
  });

  it("conta via GitHub/Google mostra avatar e e-mail", async () => {
    await renderContaTab({
      id: "u1",
      username: "bruno",
      email: "bruno@example.com",
      role: "root",
      name: "Bruno",
      avatar_url: "https://example.com/avatar.png",
    });

    expect(screen.getByText("bruno@example.com")).toBeInTheDocument();
    expect(
      document.querySelector('img[src="https://example.com/avatar.png"]'),
    ).not.toBeNull();
  });

  it("par de erro: email vazio (modo local, sem conta) não afeta a exibição do username", async () => {
    await renderContaTab({
      id: "local",
      username: "bruno",
      email: "",
      role: "root",
      name: "Bruno",
    });

    expect(screen.getByText("bruno")).toBeInTheDocument();
    expect(screen.getByText("account_role_root")).toBeInTheDocument();
  });

  it("reúne perfil, segurança, assinatura e sobre numa aba só", async () => {
    await renderContaTab({
      id: "local",
      username: "bruno",
      role: "root",
      name: "Bruno",
    });

    expect(
      screen.getByRole("heading", { name: "account_profile_title" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "account_security" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "settings_category_billing" }),
    ).toBeInTheDocument();
    expect(screen.getByTestId("billing-panel")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "settings_category_about" }),
    ).toBeInTheDocument();
    expect(screen.getByTestId("about-panel")).toBeInTheDocument();
  });
});
