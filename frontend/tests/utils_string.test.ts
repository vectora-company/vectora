/**
 * lib/utils/string/string-helpers.ts
 * Cobre o helper de truncamento usado pela interface.
 */

import { describe, it, expect } from "vitest";
import { truncate } from "../lib/utils/string/string-helpers";

describe("truncate", () => {
  it("retorna string original se <= max", () =>
    expect(truncate("hello", 10)).toBe("hello"));
  it("trunca e adiciona '...' quando > max", () =>
    expect(truncate("hello world", 5)).toBe("hello..."));
  it("exatamente no limite → não trunca", () =>
    expect(truncate("abc", 3)).toBe("abc"));
  it("string vazia → permanece vazia", () => expect(truncate("", 5)).toBe(""));
});
