/** Importação de conversas de outros agentes de código. */

export type TransferSource = "claude_code" | "codex";

export interface TransferSession {
  source: TransferSource;
  session_id: string;
  title: string;
  cwd: string;
  updated_at: string;
  imported: boolean;
}

export interface ImportResult {
  source: TransferSource;
  session_id: string;
  status: "imported" | "already_imported" | "failed";
  thread_id: string;
  error: string;
}

async function parse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as {
      detail?: unknown;
    } | null;
    throw new Error(
      typeof body?.detail === "string" ? body.detail : `HTTP ${res.status}`,
    );
  }
  return res.json() as Promise<T>;
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(path, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  return parse<T>(res);
}

export async function listTransferSessions(): Promise<TransferSession[]> {
  const res = await fetch("/chat-transfer/sessions", {
    credentials: "include",
  });
  return (await parse<{ sessions: TransferSession[] }>(res)).sessions;
}

export async function importSessions(
  sessions: Pick<TransferSession, "source" | "session_id">[],
): Promise<ImportResult[]> {
  const body = {
    sessions: sessions.map(({ source, session_id }) => ({
      source,
      session_id,
    })),
  };
  return (
    await post<{ results: ImportResult[] }>("/chat-transfer/import", body)
  ).results;
}

export function uploadTranscript(
  source: TransferSource,
  content: string,
): Promise<ImportResult> {
  return post<ImportResult>("/chat-transfer/upload", { source, content });
}
