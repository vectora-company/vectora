// @vitest-environment jsdom
/**
 * workspace-choice-registry — lembra se o usuário já escolheu o workspace de uma
 * thread, para a rota de sessão não reabrir o seletor (evita loop no confirm).
 */

import { describe, it, expect, vi, afterEach } from "vitest";
import { act, render } from "@testing-library/react";
import {
  hasWorkspaceChoice,
  confirmWorkspaceChoice,
  useHasWorkspaceChoice,
  setWorkspaceChoice,
  getWorkspaceChoice,
  workspaceIdForNewSession,
} from "../workspace-choice-registry";

function WorkspaceChoiceProbe({
  threadId,
  testId,
}: {
  threadId: string;
  testId: string;
}) {
  return (
    <output data-testid={testId}>
      {String(useHasWorkspaceChoice(threadId))}
    </output>
  );
}

afterEach(() => {
  vi.useRealTimers();
  for (const id of [
    "t1",
    "t2",
    "a",
    "b",
    "reativa",
    "timer",
    "t-novo",
    "t-expira",
    "t-confirmado",
  ]) {
    confirmWorkspaceChoice(id);
  }
});

describe("workspace-choice-registry", () => {
  it("atualiza o hook quando a escolha muda", () => {
    const view = render(
      <WorkspaceChoiceProbe threadId="reativa" testId="state" />,
    );
    expect(view.getByTestId("state").textContent).toBe("false");
    act(() =>
      setWorkspaceChoice("reativa", { kind: "existing", workspaceId: "ws-1" }),
    );
    expect(view.getByTestId("state").textContent).toBe("true");
    act(() => confirmWorkspaceChoice("reativa"));
    expect(view.getByTestId("state").textContent).toBe("false");
  });

  it("notifica o hook quando a escolha expira", () => {
    vi.useFakeTimers();
    const view = render(
      <WorkspaceChoiceProbe threadId="timer" testId="state" />,
    );
    act(() => setWorkspaceChoice("timer", { kind: "create" }));
    act(() => vi.advanceTimersByTime(5 * 60 * 1000 + 1));
    expect(view.getByTestId("state").textContent).toBe("false");
  });
  it("thread desconhecida não foi escolhida", () => {
    expect(hasWorkspaceChoice("nunca-visto")).toBe(false);
  });

  it("marca e reconhece a escolha", () => {
    setWorkspaceChoice("t1", { kind: "existing", workspaceId: "ws-1" });
    expect(hasWorkspaceChoice("t1")).toBe(true);
    expect(getWorkspaceChoice("t1")).toEqual({
      kind: "existing",
      workspaceId: "ws-1",
    });
  });

  it("a marcação expira após o TTL (5min)", () => {
    vi.useFakeTimers();
    setWorkspaceChoice("t2", { kind: "create" });
    expect(hasWorkspaceChoice("t2")).toBe(true);
    vi.advanceTimersByTime(5 * 60 * 1000 + 1);
    expect(hasWorkspaceChoice("t2")).toBe(false);
  });

  it("ids distintos não se misturam", () => {
    setWorkspaceChoice("a", { kind: "create" });
    expect(hasWorkspaceChoice("a")).toBe(true);
    expect(hasWorkspaceChoice("b")).toBe(false);
  });

  it("mantém um identificador vazio de forma reativa", () => {
    const view = render(
      <WorkspaceChoiceProbe threadId="" testId="empty-state" />,
    );
    expect(view.getByTestId("empty-state").textContent).toBe("false");
    act(() => setWorkspaceChoice("", { kind: "create" }));
    expect(view.getByTestId("empty-state").textContent).toBe("true");
    act(() => confirmWorkspaceChoice(""));
    expect(view.getByTestId("empty-state").textContent).toBe("false");
  });
});

describe("workspace-choice-registry — destino da conversa nova", () => {
  it("mantém a intenção de criar até a confirmação do backend", () => {
    setWorkspaceChoice("t-novo", { kind: "create" });
    expect(getWorkspaceChoice("t-novo")).toEqual({ kind: "create" });
    expect(hasWorkspaceChoice("t-novo")).toBe(true);
    confirmWorkspaceChoice("t-novo");
    expect(getWorkspaceChoice("t-novo")).toBeUndefined();
  });

  it("expira após o TTL (5min)", () => {
    vi.useFakeTimers();
    setWorkspaceChoice("t-expira", { kind: "create" });
    vi.advanceTimersByTime(5 * 60 * 1000 + 1);
    expect(getWorkspaceChoice("t-expira")).toBeUndefined();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("conserva escolha por conversa, sem alterar sessões não escolhidas", () => {
    setWorkspaceChoice("t-confirmado", {
      kind: "existing",
      workspaceId: "ws-1",
    });
    expect(getWorkspaceChoice("t-confirmado")).toEqual({
      kind: "existing",
      workspaceId: "ws-1",
    });
    expect(getWorkspaceChoice("outra-thread")).toBeUndefined();
  });

  it("faz a escolha explícita prevalecer sobre o workspace global", () => {
    expect(
      workspaceIdForNewSession({ kind: "create" }, "ws-antigo", false),
    ).toBeUndefined();
    expect(
      workspaceIdForNewSession(
        { kind: "existing", workspaceId: "ws-escolhido" },
        "ws-antigo",
        false,
      ),
    ).toBe("ws-escolhido");
    expect(workspaceIdForNewSession(undefined, "ws-ativo", false)).toBe(
      "ws-ativo",
    );
    expect(
      workspaceIdForNewSession(undefined, "ws-ativo", true),
    ).toBeUndefined();
  });
});
