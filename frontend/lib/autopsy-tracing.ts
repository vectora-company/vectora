import { VECTORA_API_URL } from "@/lib/constants/api";
import { safeRandomUUID } from "@/lib/utils/uuid";

type Transport = "eventsource" | "websocket";
type ClientEventName =
  | "frontend.ui.click"
  | "frontend.route.change"
  | "frontend.fetch.start"
  | "frontend.fetch.response"
  | "frontend.fetch.error"
  | "frontend.transport"
  | "frontend.runtime.error";

interface ComponentRef {
  tag: string;
  role?: string;
  component?: string;
  slot?: string;
}

interface ClientEvent {
  event_id: string;
  timestamp: string;
  event: ClientEventName;
  route: string;
  components?: ComponentRef[];
  x?: number;
  y?: number;
  page_x?: number;
  page_y?: number;
  screen_x?: number;
  screen_y?: number;
  device_pixel_ratio?: number;
  request_id?: string;
  interaction_id?: string;
  method?: string;
  endpoint?: string;
  status?: number;
  close_code?: number;
  duration_ms?: number;
  byte_count?: number;
  error_type?: string;
  transport?: Transport;
  state?: "open" | "message" | "error" | "close" | "send";
}

type ClientEventFields = Omit<
  ClientEvent,
  "timestamp" | "event" | "route" | "event_id"
> & {
  event_id?: string;
};

interface AutopsyConfig {
  enabled: boolean;
  write_key: string;
}

const MAX_QUEUE_SIZE = 2_000;
const BATCH_SIZE = 48;
const FLUSH_INTERVAL_MS = 750;
const VOLATILE_SEGMENT =
  /^(?:[0-9a-f]{8}-[0-9a-f-]{27,}|[A-Za-z0-9_-]{40,}|[^/@\s]+@[^/@\s]+)$/i;
const INTERNAL_PATHS = new Set([
  "/debug/autopsy/config",
  "/debug/autopsy/events",
]);

let installed = false;
let config: AutopsyConfig | null = null;
let flushTimer: ReturnType<typeof setInterval> | null = null;
let flushing = false;
let interactionId = "";
let interactionTimestamp = 0;
const pending: ClientEvent[] = [];

function safePath(value: string): string {
  try {
    const url = new URL(value, window.location.href);
    return url.pathname
      .split("/")
      .map((segment) => (VOLATILE_SEGMENT.test(segment) ? "{id}" : segment))
      .join("/")
      .slice(0, 256);
  } catch {
    return "";
  }
}

function routePath(): string {
  return safePath(window.location.pathname);
}

function autopsyUrl(path: "config" | "events"): string {
  const base = VECTORA_API_URL.replace(/\/+$/, "");
  return new URL(
    `${base}/debug/autopsy/${path}`,
    window.location.href,
  ).toString();
}

function eventId(): string {
  return safeRandomUUID();
}

function enqueue(event: ClientEventName, fields: ClientEventFields = {}): void {
  if (!config?.enabled) return;
  if (pending.length >= MAX_QUEUE_SIZE) pending.shift();
  pending.push({
    event_id: eventId(),
    timestamp: new Date().toISOString(),
    event,
    route: routePath(),
    ...fields,
  });
}

function componentPath(target: EventTarget | null): ComponentRef[] {
  if (!(target instanceof Element)) return [];
  const path: ComponentRef[] = [];
  let node: Element | null = target;
  while (node && path.length < 8) {
    const entry: ComponentRef = { tag: node.tagName.toLowerCase() };
    const role = node.getAttribute("role");
    const component = node.getAttribute("data-autopsy-component");
    const slot = node.getAttribute("data-slot");
    if (role) entry.role = role.slice(0, 48);
    if (component) entry.component = component.slice(0, 100);
    if (slot) entry.slot = slot.slice(0, 100);
    path.push(entry);
    if (node.id === "root") break;
    node = node.parentElement;
  }
  return path;
}

function emitClick(event: MouseEvent): void {
  const id = eventId();
  interactionId = id;
  interactionTimestamp = Date.now();
  enqueue("frontend.ui.click", {
    event_id: id,
    components: componentPath(event.target),
    x: event.clientX,
    y: event.clientY,
    page_x: event.pageX,
    page_y: event.pageY,
    screen_x: event.screenX,
    screen_y: event.screenY,
    device_pixel_ratio: window.devicePixelRatio,
  });
}

function currentInteraction(): string | undefined {
  return Date.now() - interactionTimestamp < 5_000 ? interactionId : undefined;
}

function isAppBackend(url: URL): boolean {
  const apiBase = VECTORA_API_URL
    ? new URL(VECTORA_API_URL, window.location.href)
    : new URL(window.location.origin);
  return url.origin === apiBase.origin && !INTERNAL_PATHS.has(url.pathname);
}

function mergeHeaders(input: RequestInfo | URL, init?: RequestInit): Headers {
  const headers = new Headers(
    input instanceof Request ? input.headers : undefined,
  );
  new Headers(init?.headers).forEach((value, key) => headers.set(key, value));
  return headers;
}

function installFetchTracing(): void {
  const nativeFetch = window.fetch.bind(window);
  window.fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    if (!config?.enabled) return nativeFetch(input, init);
    let url: URL;
    try {
      const rawUrl = input instanceof Request ? input.url : String(input);
      url = new URL(rawUrl, window.location.href);
    } catch {
      return nativeFetch(input, init);
    }
    if (!isAppBackend(url)) return nativeFetch(input, init);

    const requestId = eventId();
    const linkedInteraction = currentInteraction();
    const method = (
      init?.method ?? (input instanceof Request ? input.method : "GET")
    )
      .toUpperCase()
      .slice(0, 12);
    const headers = mergeHeaders(input, init);
    headers.set("X-Request-ID", requestId);
    headers.set("X-Correlation-ID", requestId);
    if (linkedInteraction) {
      headers.set("X-Vectora-Interaction-ID", linkedInteraction);
    }
    const started = performance.now();
    enqueue("frontend.fetch.start", {
      request_id: requestId,
      interaction_id: linkedInteraction,
      method,
      endpoint: safePath(url.href),
    });
    try {
      const response = await nativeFetch(input, { ...init, headers });
      const length = Number(response.headers.get("content-length"));
      enqueue("frontend.fetch.response", {
        request_id: requestId,
        interaction_id: linkedInteraction,
        method,
        endpoint: safePath(url.href),
        status: response.status,
        duration_ms: Math.round((performance.now() - started) * 1000) / 1000,
        ...(Number.isFinite(length) && length >= 0
          ? { byte_count: length }
          : {}),
      });
      return response;
    } catch (error) {
      enqueue("frontend.fetch.error", {
        request_id: requestId,
        interaction_id: linkedInteraction,
        method,
        endpoint: safePath(url.href),
        duration_ms: Math.round((performance.now() - started) * 1000) / 1000,
        error_type:
          error instanceof Error ? error.name.slice(0, 100) : "UnknownError",
      });
      throw error;
    }
  };
}

function installClickTracing(): void {
  document.addEventListener(
    "click",
    (event) => {
      if (event instanceof MouseEvent) emitClick(event);
    },
    true,
  );
}

function installRouteTracing(): void {
  let lastPath = routePath();
  const recordRoute = () => {
    const currentPath = routePath();
    if (currentPath === lastPath) return;
    lastPath = currentPath;
    enqueue("frontend.route.change", { endpoint: currentPath });
  };
  for (const method of ["pushState", "replaceState"] as const) {
    const original = history[method].bind(history) as (
      data: unknown,
      unused: string,
      url?: string | URL | null,
    ) => void;
    history[method] = ((
      data: unknown,
      unused: string,
      url?: string | URL | null,
    ) => {
      const result = original(data, unused, url);
      recordRoute();
      return result;
    }) as History[typeof method];
  }
  window.addEventListener("popstate", recordRoute);
}

function installRuntimeErrorTracing(): void {
  window.addEventListener("error", (event) => {
    enqueue("frontend.runtime.error", {
      error_type:
        event.error instanceof Error
          ? event.error.name.slice(0, 100)
          : "WindowError",
    });
  });
  window.addEventListener("unhandledrejection", (event) => {
    enqueue("frontend.runtime.error", {
      error_type:
        event.reason instanceof Error
          ? event.reason.name.slice(0, 100)
          : "UnhandledRejection",
    });
  });
}

function installTransportTracing(): void {
  const NativeEventSource = window.EventSource;
  window.EventSource = new Proxy(NativeEventSource, {
    construct(target, args, newTarget) {
      const url = new URL(String(args[0]), window.location.href);
      const stream = Reflect.construct(target, args, newTarget) as EventSource;
      const linkedInteraction = currentInteraction();
      const record = (state: ClientEvent["state"], byteCount?: number) =>
        enqueue("frontend.transport", {
          transport: "eventsource",
          state,
          endpoint: safePath(url.href),
          interaction_id: linkedInteraction,
          byte_count: byteCount,
        });
      stream.addEventListener("open", () => record("open"));
      stream.addEventListener("error", () => record("error"));
      stream.addEventListener("message", (event: MessageEvent) =>
        record(
          "message",
          typeof event.data === "string"
            ? new TextEncoder().encode(event.data).byteLength
            : 0,
        ),
      );
      return stream;
    },
  });

  const NativeWebSocket = window.WebSocket;
  window.WebSocket = new Proxy(NativeWebSocket, {
    construct(target, args, newTarget) {
      const url = new URL(String(args[0]), window.location.href);
      const socket = Reflect.construct(target, args, newTarget) as WebSocket;
      const linkedInteraction = currentInteraction();
      const record = (state: ClientEvent["state"], byteCount?: number) =>
        enqueue("frontend.transport", {
          transport: "websocket",
          state,
          endpoint: safePath(url.href),
          interaction_id: linkedInteraction,
          byte_count: byteCount,
        });
      socket.addEventListener("open", () => record("open"));
      socket.addEventListener("error", () => record("error"));
      socket.addEventListener("close", (event) => {
        enqueue("frontend.transport", {
          transport: "websocket",
          state: "close",
          endpoint: safePath(url.href),
          interaction_id: linkedInteraction,
          close_code: event.code,
        });
      });
      socket.addEventListener("message", (event: MessageEvent) => {
        const size =
          typeof event.data === "string"
            ? new TextEncoder().encode(event.data).byteLength
            : event.data instanceof Blob
              ? event.data.size
              : event.data instanceof ArrayBuffer
                ? event.data.byteLength
                : 0;
        record("message", size);
      });
      const nativeSend = socket.send.bind(socket);
      socket.send = (data: Parameters<WebSocket["send"]>[0]) => {
        const size =
          typeof data === "string"
            ? new TextEncoder().encode(data).byteLength
            : data instanceof Blob
              ? data.size
              : data instanceof ArrayBuffer
                ? data.byteLength
                : ArrayBuffer.isView(data)
                  ? data.byteLength
                  : 0;
        record("send", size);
        nativeSend(data);
      };
      return socket;
    },
  });
}

async function flush(): Promise<void> {
  if (!config?.enabled || flushing || pending.length === 0) return;
  flushing = true;
  const batch = pending.splice(0, BATCH_SIZE);
  const requestId = eventId();
  try {
    const response = await window.fetch(autopsyUrl("events"), {
      method: "POST",
      keepalive: true,
      headers: {
        "Content-Type": "application/json",
        "X-Vectora-Autopsy-Key": config.write_key,
        "X-Request-ID": requestId,
        "X-Correlation-ID": requestId,
      },
      body: JSON.stringify({ events: batch }),
    });
    if (!response.ok) pending.unshift(...batch);
  } catch {
    pending.unshift(...batch);
  } finally {
    if (pending.length > MAX_QUEUE_SIZE)
      pending.splice(0, pending.length - MAX_QUEUE_SIZE);
    flushing = false;
  }
}

export function installAutopsyTracing(): void {
  if (
    installed ||
    typeof window === "undefined" ||
    typeof document === "undefined"
  )
    return;
  installed = true;
  const nativeFetch = window.fetch.bind(window);
  void nativeFetch(autopsyUrl("config"), {
    credentials: "include",
    cache: "no-store",
  })
    .then((response) =>
      response.ok ? (response.json() as Promise<AutopsyConfig>) : null,
    )
    .then((result) => {
      if (!result?.enabled || !result.write_key) return;
      config = result;
      installFetchTracing();
      installClickTracing();
      installRouteTracing();
      installRuntimeErrorTracing();
      installTransportTracing();
      enqueue("frontend.route.change", { endpoint: routePath() });
      flushTimer = setInterval(() => void flush(), FLUSH_INTERVAL_MS);
      window.addEventListener("pagehide", () => void flush());
    })
    .catch(() => undefined);
}
