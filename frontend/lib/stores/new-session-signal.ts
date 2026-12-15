import type { WorkspaceChoice } from "./workspace-choice-registry";
import { useWorkspacesStore } from "./workspaces-store";

/** Escolha feita antes de a rota gerar o id local da conversa nova. */
let pendingWorkspaceChoice: WorkspaceChoice | undefined;

export function signalWorkspaceChoiceForNewSession(
  workspaceId: string | null,
): void {
  if (workspaceId) {
    pendingWorkspaceChoice = { kind: "existing", workspaceId };
    void useWorkspacesStore.getState().setActive(workspaceId);
    return;
  }
  pendingWorkspaceChoice = { kind: "create" };
}

export function consumeWorkspaceChoiceForNewSession():
  WorkspaceChoice | undefined {
  const choice = pendingWorkspaceChoice;
  pendingWorkspaceChoice = undefined;
  return choice;
}
