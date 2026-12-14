import { m } from "@/lib/paraglide/messages";
import { safeRandomUUID } from "@/lib/utils/uuid";
import { useToastStore } from "./toast-store";
import { useWorkspacesStore } from "./workspaces-store";

/** Resolve e ativa o workspace escolhido antes de navegar para uma sessão nova. */
export async function prepareNewCodeWorkspace(
  selectedWorkspaceId: string | null,
): Promise<string | null> {
  const workspaces = useWorkspacesStore.getState();
  let workspaceId: string;

  if (selectedWorkspaceId === null) {
    const result = await workspaces.createForSession(safeRandomUUID());
    if (!result.ok) return null;
    workspaceId = result.data.id;
  } else {
    if (
      !workspaces.workspaces.some(
        (workspace) => workspace.id === selectedWorkspaceId,
      )
    ) {
      useToastStore.getState().error(m.workspaces_error_unexpected_response());
      return null;
    }
    if (!(await workspaces.setActive(selectedWorkspaceId))) {
      useToastStore.getState().error(m.workspaces_error_unexpected_response());
      return null;
    }
    workspaceId = selectedWorkspaceId;
  }

  return workspaceId;
}
