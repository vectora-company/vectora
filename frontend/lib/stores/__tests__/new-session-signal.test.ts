import { beforeEach, describe, expect, it, vi } from "vitest";
import {
  consumeWorkspaceChoiceForNewSession,
  signalWorkspaceChoiceForNewSession,
} from "../new-session-signal";
import { useWorkspacesStore } from "../workspaces-store";

beforeEach(() => {
  consumeWorkspaceChoiceForNewSession();
});

describe("escolha de workspace antes da criação do id local", () => {
  it("preserva o workspace existente como intenção tipada", () => {
    const setActive = vi.fn().mockResolvedValue(undefined);
    useWorkspacesStore.setState({ setActive });

    signalWorkspaceChoiceForNewSession("ws-escolhido");

    expect(setActive).toHaveBeenCalledWith("ws-escolhido");
    expect(consumeWorkspaceChoiceForNewSession()).toEqual({
      kind: "existing",
      workspaceId: "ws-escolhido",
    });
    expect(consumeWorkspaceChoiceForNewSession()).toBeUndefined();
  });

  it("preserva a escolha de criar workspace sem tocar no workspace ativo", () => {
    const setActive = vi.fn().mockResolvedValue(undefined);
    useWorkspacesStore.setState({ setActive });

    signalWorkspaceChoiceForNewSession(null);

    expect(setActive).not.toHaveBeenCalled();
    expect(consumeWorkspaceChoiceForNewSession()).toEqual({ kind: "create" });
  });

  it("uma nova decisão substitui a anterior antes da navegação", () => {
    signalWorkspaceChoiceForNewSession("ws-antigo");
    signalWorkspaceChoiceForNewSession(null);

    expect(consumeWorkspaceChoiceForNewSession()).toEqual({ kind: "create" });
  });
});
