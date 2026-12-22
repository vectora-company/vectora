"use client";

import { Download, FolderOpen } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { m } from "@/lib/paraglide/messages";
import type { TransferConfig } from "@/lib/contracts/transfer";
import { hydrateFromBackend } from "@/lib/stores/settings-store";

type Kind = "config" | "users" | "data";
type Role = "viewer" | "member" | "admin" | "root";
type UserPreview = {
  source_id: string;
  name: string;
  username: string;
  proposed_role: Role;
};
type RecordPreview = {
  kind: "workspace" | "conversation" | "memory" | "artifact";
  source_id: string;
  owner: string;
  workspace: string | null;
};
type Payload =
  TransferConfig | { users: UserPreview[] } | { records: RecordPreview[] };
type Destinations = {
  users: { id: string; name: string }[];
  workspaces: { id: string; name: string; owner: string }[];
};
type Capability = {
  id: string;
  implemented: boolean;
  installed: boolean | null;
  authorized: boolean | null;
  configured: boolean | null;
};

const extensions: Record<Kind, string> = {
  config: ".vectora-config",
  users: ".vectora-users",
  data: ".vectora-data",
};
const labels = {
  config: m.transfer_config,
  users: m.transfer_users,
  data: m.transfer_data,
};

async function post(
  kind: Kind,
  operation: string,
  body: object,
): Promise<Record<string, unknown>> {
  const response = await fetch(`/settings/transfer/${kind}/${operation}`, {
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error(m.transfer_error());
  return (await response.json()) as Record<string, unknown>;
}

function encode(bytes: Uint8Array): string {
  let binary = "";
  for (let offset = 0; offset < bytes.length; offset += 8192) {
    binary += String.fromCharCode(...bytes.subarray(offset, offset + 8192));
  }
  return btoa(binary);
}

function download(base64: string, name: string): void {
  const bytes = Uint8Array.from(atob(base64), (char) => char.charCodeAt(0));
  const url = URL.createObjectURL(
    new Blob([bytes], { type: "application/json" }),
  );
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function TransferPanel({
  kind,
  importOnly = false,
}: {
  kind: Kind;
  importOnly?: boolean;
}) {
  const [caps, setCaps] = useState<Capability[]>([]);
  const [password, setPassword] = useState("");
  const [file, setFile] = useState("");
  const [payload, setPayload] = useState<Payload | null>(null);
  const [current, setCurrent] = useState<TransferConfig>({});
  const [canApplyTimezone, setCanApplyTimezone] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const [roles, setRoles] = useState<Record<string, Role>>({});
  const [destinations, setDestinations] = useState<Destinations>({
    users: [],
    workspaces: [],
  });
  const [workspaceNames, setWorkspaceNames] = useState<Record<string, string>>(
    {},
  );
  const [owners, setOwners] = useState<Record<string, string>>({});
  const [workspaces, setWorkspaces] = useState<Record<string, string>>({});
  const [invitations, setInvitations] = useState<Record<string, string>>({});
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    let live = true;
    void fetch("/protocol/capabilities", { credentials: "include" })
      .then(async (response) => {
        if (response.ok && live) {
          const data = (await response.json()) as {
            capabilities: Capability[];
          };
          if (live)
            setCaps(
              Array.isArray(data?.capabilities)
                ? data.capabilities.filter((cap) => typeof cap?.id === "string")
                : [],
            );
        }
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);
  useEffect(() => {
    if (kind !== "data") return;
    let live = true;
    void fetch("/settings/transfer/destinations", { credentials: "include" })
      .then(async (response) => {
        if (response.ok && live)
          setDestinations((await response.json()) as Destinations);
      })
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, [kind]);
  const available = (op: string) =>
    caps.some(
      (cap) =>
        cap.id === `transfer.${kind}.${op}` &&
        cap.implemented &&
        cap.installed === true &&
        cap.configured === true &&
        cap.authorized === true,
    );
  if (!available("import") && (!available("export") || importOnly)) return null;

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setMessage("");
    try {
      await action();
    } catch {
      setMessage(m.transfer_error());
    } finally {
      setBusy(false);
    }
  }

  async function inspectEncoded(encoded: string) {
    setPayload(null);
    setInvitations({});
    setFile("");
    const result = await post(kind, "inspect", {
      file: encoded,
      password: password || null,
    });
    const parsed = result.payload as Payload;
    setFile(encoded);
    setPayload(parsed);
    setCurrent((result.current ?? {}) as TransferConfig);
    setCanApplyTimezone(result.can_apply_timezone === true);
    setSelected([]);
    setRoles({});
    setOwners({});
    setWorkspaces({});
  }

  async function inspect(selectedFile: File) {
    if (
      !selectedFile.name.endsWith(extensions[kind]) ||
      selectedFile.size > 32 * 1024 * 1024
    ) {
      throw new Error(m.transfer_error());
    }
    await inspectEncoded(
      encode(new Uint8Array(await selectedFile.arrayBuffer())),
    );
  }

  async function apply() {
    const result = await post(kind, "apply", {
      file,
      password: password || null,
      selected,
      roles,
      owners,
      workspaces,
    });
    if (kind === "config") await hydrateFromBackend();
    if (kind === "users")
      setInvitations((result.invitations ?? {}) as Record<string, string>);
    setPayload(null);
    setFile("");
    setPassword("");
    setMessage(m.transfer_done());
  }

  const records = payload && "records" in payload ? payload.records : [];
  const userList = payload && "users" in payload ? payload.users : [];
  const ownerIds = [...new Set(records.map((record) => record.owner))];
  const workspaceIds = [
    ...new Set(
      records.flatMap((record) =>
        record.kind === "workspace"
          ? [record.source_id]
          : record.workspace
            ? [record.workspace]
            : [],
      ),
    ),
  ];
  async function createWorkspace(id: string) {
    const record = records.find(
      (item) => item.kind === "workspace" && item.source_id === id,
    );
    if (!record || record.kind !== "workspace" || !owners[record.owner])
      throw new Error();
    const response = await fetch("/settings/transfer/workspaces", {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        owner: owners[record.owner],
        name: workspaceNames[id] || m.transfer_workspace_name(),
      }),
    });
    if (!response.ok) throw new Error();
    const result = (await response.json()) as { id: string };
    setWorkspaces((previous) => ({ ...previous, [id]: result.id }));
  }
  return (
    <section className="space-y-3" aria-label={labels[kind]()}>
      <h3 className="text-sm font-medium">{labels[kind]()}</h3>
      {kind === "data" && (
        <p className="text-xs text-muted-foreground">
          {m.transfer_export_scope()}
        </p>
      )}
      <label className="grid gap-1 text-sm">
        {m.transfer_password()}
        <Input
          type="password"
          autoComplete="new-password"
          value={password}
          onChange={(event) => {
            setPassword(event.target.value);
            setPayload(null);
            setFile("");
          }}
        />
      </label>
      <p className="text-xs text-muted-foreground">
        {m.transfer_password_help()}
      </p>
      <div className="flex flex-wrap gap-2">
        {!importOnly && available("export") && (
          <Button
            disabled={busy || (kind === "users" && !password)}
            onClick={() =>
              void run(async () => {
                const result = await post(kind, "export", {
                  password: password || null,
                });
                if (typeof result.file !== "string") throw new Error();
                if (window.vectora?.transferFile)
                  await window.vectora.transferFile("write", kind, result.file);
                else download(result.file, `vectora${extensions[kind]}`);
              })
            }
          >
            <Download size={16} />
            {m.transfer_export()}
          </Button>
        )}
        {available("import") && (
          <>
            <input
              ref={input}
              type="file"
              hidden
              accept={extensions[kind]}
              onChange={(event) => {
                const selectedFile = event.target.files?.[0];
                event.target.value = "";
                if (selectedFile) void run(() => inspect(selectedFile));
              }}
            />
            <Button
              variant="outline"
              disabled={busy}
              onClick={() => {
                if (window.vectora?.transferFile) {
                  void run(async () => {
                    const result = await window.vectora?.transferFile?.(
                      "read",
                      kind,
                    );
                    if (typeof result === "string")
                      await inspectEncoded(result);
                  });
                } else input.current?.click();
              }}
            >
              <FolderOpen size={16} />
              {m.transfer_import()}
            </Button>
          </>
        )}
      </div>
      {payload && (
        <div className="space-y-2 rounded-md border border-border p-3">
          <h4 className="text-sm font-medium">{m.transfer_preview()}</h4>
          {kind === "config" &&
            Object.entries(payload)
              .filter(([, value]) => value != null)
              .map(([key, value]) => (
                <label key={key} className="flex items-start gap-2 text-sm">
                  <input
                    type="checkbox"
                    disabled={key === "timezone" && !canApplyTimezone}
                    checked={selected.includes(key)}
                    onChange={(event) =>
                      setSelected((prev) =>
                        event.target.checked
                          ? [...prev, key]
                          : prev.filter((item) => item !== key),
                      )
                    }
                  />
                  <span>
                    {key} · {m.transfer_current()}:{" "}
                    {String(current[key as keyof TransferConfig] ?? "—")} ·{" "}
                    {m.transfer_incoming()}: {String(value)}
                  </span>
                </label>
              ))}
          {userList.map((user) => (
            <label key={user.source_id} className="grid gap-1 text-sm">
              {user.name} · {user.username} · · {m.transfer_role()}
              <select
                className="rounded border border-input bg-background p-1"
                value={roles[user.source_id] ?? ""}
                onChange={(event) =>
                  setRoles((prev) => {
                    const next = { ...prev };
                    if (event.target.value)
                      next[user.source_id] = event.target.value as Role;
                    else delete next[user.source_id];
                    return next;
                  })
                }
              >
                <option value="">{m.transfer_none()}</option>
                {(["viewer", "member", "admin", "root"] as const).map(
                  (role) => (
                    <option key={role} value={role}>
                      {role}
                    </option>
                  ),
                )}
              </select>
            </label>
          ))}
          {ownerIds.map((id, index) => (
            <label key={id} className="grid gap-1 text-sm">
              {m.transfer_owner()} {index + 1}
              <select
                className="rounded border border-input bg-background p-1"
                value={owners[id] ?? ""}
                onChange={(event) => {
                  setOwners({ ...owners, [id]: event.target.value });
                  setWorkspaces({});
                }}
              >
                <option value="">{m.transfer_none()}</option>
                {destinations.users.map((user) => (
                  <option key={user.id} value={user.id}>
                    {user.name}
                  </option>
                ))}
              </select>
            </label>
          ))}
          {workspaceIds.map((id, index) => {
            const source =
              records.find(
                (record) =>
                  record.kind === "workspace" && record.source_id === id,
              ) ?? records.find((record) => record.workspace === id);
            return (
              <div key={id} className="grid gap-1 text-sm">
                <label className="grid gap-1">
                  {m.transfer_workspace()} {index + 1}
                  <select
                    className="rounded border border-input bg-background p-1"
                    value={workspaces[id] ?? ""}
                    onChange={(event) =>
                      setWorkspaces({ ...workspaces, [id]: event.target.value })
                    }
                  >
                    <option value="">{m.transfer_none()}</option>
                    {destinations.workspaces
                      .filter((ws) => ws.owner === owners[source?.owner ?? ""])
                      .map((ws) => (
                        <option key={ws.id} value={ws.id}>
                          {ws.name}
                        </option>
                      ))}
                  </select>
                </label>
                {source?.kind === "workspace" && (
                  <>
                    <Input
                      aria-label={m.transfer_workspace_name()}
                      placeholder={m.transfer_workspace_name()}
                      value={workspaceNames[id] ?? ""}
                      onChange={(event) =>
                        setWorkspaceNames({
                          ...workspaceNames,
                          [id]: event.target.value,
                        })
                      }
                    />
                    <Button
                      type="button"
                      variant="outline"
                      disabled={busy || !owners[source.owner]}
                      onClick={() => void run(() => createWorkspace(id))}
                    >
                      {m.transfer_create_workspace()}
                    </Button>
                  </>
                )}
              </div>
            );
          })}
          <Button
            disabled={
              busy ||
              (kind === "config" && !selected.length) ||
              (kind === "users" && !Object.keys(roles).length)
            }
            onClick={() => void run(apply)}
          >
            {m.transfer_apply()}
          </Button>
        </div>
      )}
      {!!Object.keys(invitations).length && (
        <div className="space-y-1 text-sm">
          <p>{m.transfer_links()}</p>
          {Object.entries(invitations).map(([id, token]) => (
            <p key={id} className="break-all">
              {id}: {token}
            </p>
          ))}
        </div>
      )}
      {message && (
        <p role="status" className="text-sm">
          {message}
        </p>
      )}
    </section>
  );
}
