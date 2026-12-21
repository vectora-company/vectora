import { describe, expect, it, vi } from "vitest";
import {
  capabilityImplemented,
  capabilityAvailable,
  fetchProtocolCapabilities,
} from "../use-protocol-capabilities";

describe("protocol discovery", () => {
  it("validates discovery and preserves unknown capability state", async () => {
    const payload = {
      protocol_version: "1",
      backend: "python",
      capabilities: [
        {
          id: "chat.stream",
          implemented: true,
          installed: null,
          configured: null,
          authorized: null,
        },
      ],
    };
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({ ok: true, json: async () => payload }),
    );
    try {
      const result = await fetchProtocolCapabilities();
      expect(capabilityImplemented(result, "chat.stream")).toBe(true);
      expect(capabilityImplemented(result, "unknown")).toBeUndefined();
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("rejects incompatible protocol versions", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({
          protocol_version: "2",
          backend: "python",
          capabilities: [],
        }),
      }),
    );
    try {
      await expect(fetchProtocolCapabilities()).rejects.toThrow();
    } finally {
      vi.unstubAllGlobals();
    }
  });
});

it("blocks explicitly unavailable capabilities", () => {
  const capabilities = {
    protocol_version: "1" as const,
    backend: "python" as const,
    capabilities: [
      {
        id: "threads.create",
        implemented: true,
        installed: false,
        configured: true,
        authorized: true,
      },
    ],
  };
  expect(capabilityAvailable(capabilities, "threads.create")).toBe(false);
  capabilities.capabilities[0]!.installed = true;
  expect(capabilityAvailable(capabilities, "threads.create")).toBe(true);
  capabilities.capabilities[0]!.authorized = false;
  expect(capabilityAvailable(capabilities, "threads.create")).toBe(false);
});

it("preserva estado desconhecido sem esconder uma capacidade implementada", () => {
  const caps = {
    protocol_version: "1" as const,
    backend: "python" as const,
    capabilities: [
      {
        id: "chat.stream",
        implemented: true,
        installed: true,
        configured: null,
        authorized: true,
      },
    ],
  };
  expect(capabilityAvailable(caps, "chat.stream")).toBeUndefined();
  caps.capabilities[0]!.implemented = false;
  expect(capabilityAvailable(caps, "chat.stream")).toBe(false);
});
