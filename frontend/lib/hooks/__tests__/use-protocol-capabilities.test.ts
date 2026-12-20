import { describe, expect, it, vi } from "vitest";
import {
  capabilityAvailable,
  capabilityImplemented,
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

  it("availability requires implemented and not explicitly blocked", () => {
    const base = {
      protocol_version: "1" as const,
      backend: "python" as const,
    };
    const entry = (overrides: Record<string, unknown>) => ({
      ...base,
      capabilities: [
        {
          id: "chat.stream",
          implemented: true,
          installed: null,
          configured: null,
          authorized: null,
          ...overrides,
        },
      ],
    });
    expect(capabilityAvailable(entry({}), "chat.stream")).toBe(true);
    expect(
      capabilityAvailable(entry({ configured: false }), "chat.stream"),
    ).toBe(false);
    expect(
      capabilityAvailable(entry({ authorized: false }), "chat.stream"),
    ).toBe(false);
    expect(
      capabilityAvailable(entry({ implemented: false }), "chat.stream"),
    ).toBe(false);
    expect(capabilityAvailable(entry({}), "unknown")).toBeUndefined();
    expect(capabilityAvailable(undefined, "chat.stream")).toBeUndefined();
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
