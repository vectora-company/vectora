import * as http from "node:http";
import type { Socket } from "node:net";

const TERMINAL_PATH = "/vectora.terminal.v1/ws";

/** Expose only the terminal upgrade while retaining the backend's IPC transport. */
export async function createTerminalProxy(
  transport: () => http.RequestOptions,
): Promise<{ origin: string; close: () => void }> {
  const sockets = new Set<Socket>();
  const server = http.createServer((_request, response) => {
    response.writeHead(404).end();
  });
  server.on("connection", (socket) => {
    sockets.add(socket);
    socket.once("close", () => sockets.delete(socket));
  });
  server.on("upgrade", (request, socket, head) => {
    const rawPath = request.url ?? "";
    if (
      request.method !== "GET" ||
      rawPath.split("?", 1)[0] !== TERMINAL_PATH ||
      request.headers.origin !== "vectora-app://app"
    ) {
      socket.end("HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n");
      return;
    }
    const upstream = http.request({
      ...transport(),
      method: "GET",
      path: rawPath,
      headers: {
        ...request.headers,
        ...transport().headers,
        host: "localhost",
        connection: "Upgrade",
        upgrade: "websocket",
      },
    });
    upstream.on("upgrade", (response, peer, upstreamHead) => {
      const status = `HTTP/1.1 ${response.statusCode} ${response.statusMessage}\r\n`;
      const headers = response.rawHeaders;
      let wire = status;
      for (let i = 0; i < headers.length; i += 2) {
        wire += `${headers[i]}: ${headers[i + 1]}\r\n`;
      }
      socket.write(wire + "\r\n");
      if (upstreamHead.length) socket.write(upstreamHead);
      if (head.length) peer.write(head);
      socket.pipe(peer).pipe(socket);
      socket.on("error", () => peer.destroy());
      peer.on("error", () => socket.destroy());
      socket.once("close", () => peer.destroy());
      peer.once("close", () => socket.destroy());
    });
    upstream.on("response", () =>
      socket.end("HTTP/1.1 502 Bad Gateway\r\nConnection: close\r\n\r\n"),
    );
    upstream.on("error", () => socket.destroy());
    socket.once("close", () => upstream.destroy());
    upstream.end();
  });
  await new Promise<void>((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", resolve);
  });
  const address = server.address();
  if (!address || typeof address === "string") {
    server.close();
    throw new Error("Terminal proxy address unavailable");
  }
  return {
    origin: `ws://127.0.0.1:${address.port}`,
    close: () => {
      for (const socket of sockets) socket.destroy();
      server.close();
    },
  };
}
