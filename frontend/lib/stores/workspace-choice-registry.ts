import { useSyncExternalStore } from "react";

/** Intenção de workspace escolhida para uma conversa nova. */
export type WorkspaceChoice =
  { kind: "existing"; workspaceId: string } | { kind: "create" };

interface WorkspaceChoiceEntry {
  choice: WorkspaceChoice;
  selectedAt: number;
}

const TTL_MS = 5 * 60 * 1000;
const choices = new Map<string, WorkspaceChoiceEntry>();
const listeners = new Map<string, Set<() => void>>();
const expiryTimers = new Map<string, ReturnType<typeof setTimeout>>();

function notify(threadId: string): void {
  listeners.get(threadId)?.forEach((listener) => listener());
}

function subscribeWorkspaceChoice(
  threadId: string,
  listener: () => void,
): () => void {
  const bucket = listeners.get(threadId) ?? new Set<() => void>();
  bucket.add(listener);
  listeners.set(threadId, bucket);
  return () => {
    bucket.delete(listener);
    if (!bucket.size) listeners.delete(threadId);
  };
}

/** Registra a escolha explícita como um único estado discriminado. */
export function setWorkspaceChoice(
  threadId: string,
  choice: WorkspaceChoice,
): void {
  const previousTimer = expiryTimers.get(threadId);
  if (previousTimer) clearTimeout(previousTimer);
  const selectedAt = Date.now();
  choices.set(threadId, { choice, selectedAt });
  expiryTimers.set(
    threadId,
    setTimeout(() => {
      if (choices.get(threadId)?.selectedAt !== selectedAt) return;
      choices.delete(threadId);
      expiryTimers.delete(threadId);
      notify(threadId);
    }, TTL_MS + 1),
  );
  notify(threadId);
}

/** Retorna a escolha enquanto a sessão nova ainda não foi confirmada pelo backend. */
export function getWorkspaceChoice(
  threadId: string,
): WorkspaceChoice | undefined {
  const entry = choices.get(threadId);
  if (!entry) return undefined;
  return Date.now() - entry.selectedAt <= TTL_MS ? entry.choice : undefined;
}

/** Aplica a escolha explícita da conversa antes de considerar o workspace global. */
export function workspaceIdForNewSession(
  choice: WorkspaceChoice | undefined,
  activeWorkspaceId: string | null,
  chatMode: boolean,
): string | undefined {
  if (chatMode || choice?.kind === "create") return undefined;
  if (choice?.kind === "existing") return choice.workspaceId;
  return activeWorkspaceId ?? undefined;
}

export function hasWorkspaceChoice(threadId: string): boolean {
  return getWorkspaceChoice(threadId) !== undefined;
}

/** Remove a escolha depois que o workspace foi associado à sessão. */
export function confirmWorkspaceChoice(threadId: string): void {
  const timer = expiryTimers.get(threadId);
  if (timer) clearTimeout(timer);
  expiryTimers.delete(threadId);
  choices.delete(threadId);
  notify(threadId);
}

export function useHasWorkspaceChoice(threadId: string): boolean {
  return useSyncExternalStore(
    (listener) => subscribeWorkspaceChoice(threadId, listener),
    () => hasWorkspaceChoice(threadId),
    () => false,
  );
}
