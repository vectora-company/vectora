import * as http from "node:http";
import { connect } from "node:net";
import { afterEach, describe, expect, it } from "vitest";
import { createTerminalProxy } from "../terminal-proxy.js";

const cleanup: (() => void)[] = [];
afterEach(() => {
  for (const close of cleanup.splice(0).toReversed()) close();
});

function requestUpgrade(
  origin: string,
  path: string,
  sender: string,
): Promise<string> {
  const url = new URL(origin);
  return new Promise((resolve, reject) => {
    const socket = connect(Number(url.port), "127.0.0.1", () => {
      socket.write(
        `GET ${path} HTTP/1.1\r\nHost: localhost\r\nOrigin: ${sender}\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n\r\n`,
      );
    });
    socket.once("error", reject);
    socket.once("data", (data) => {
      resolve(data.toString());
      socket.destroy();
    });
  });
}

describe("terminal IPC proxy", () => {
  it("forwards only the terminal upgrade from the desktop origin", async () => {
    const upstream = http.createServer();
    const paths: string[] = [];
    upstream.on("upgrade", (request, socket) => {
      paths.push(request.url ?? "");
      socket.end(
        "HTTP/1.1 101 Switching Protocols\r\nConnection: Upgrade\r\nUpgrade: websocket\r\n\r\n",
      );
    });
    await new Promise<void>((resolve) =>
      upstream.listen(0, "127.0.0.1", resolve),
    );
    cleanup.push(() => upstream.close());
    const address = upstream.address();
    if (!address || typeof address === "string")
      throw new Error("missing address");
    const proxy = await createTerminalProxy(() => ({
      host: "127.0.0.1",
      port: address.port,
    }));
    cleanup.push(proxy.close);
    expect(
      await requestUpgrade(proxy.origin, "/other", "vectora-app://app"),
    ).toContain("403");
    expect(
      await requestUpgrade(
        proxy.origin,
        "/vectora.terminal.v1/ws",
        "https://example.org",
      ),
    ).toContain("403");
    expect(
      await requestUpgrade(
        proxy.origin,
        "/vectora.terminal.v1/ws?token=test",
        "vectora-app://app",
      ),
    ).toContain("101");
    expect(paths).toEqual(["/vectora.terminal.v1/ws?token=test"]);
    const response = await fetch(
      proxy.origin.replace("ws:", "http:") + "/health",
    );
    expect(response.status).toBe(404);
  });
});
