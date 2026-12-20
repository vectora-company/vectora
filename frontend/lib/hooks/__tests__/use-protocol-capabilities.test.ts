import { describe, expect, it, vi } from "vitest";
import {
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
