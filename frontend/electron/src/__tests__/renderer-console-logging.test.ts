import { describe, expect, it } from "vitest";
import { rendererConsoleMethod } from "../renderer-console-logging";

describe("rendererConsoleMethod", () => {
  it("não encaminha logs verbosos nem informativos do renderer", () => {
    expect(rendererConsoleMethod(0)).toBeUndefined();
    expect(rendererConsoleMethod(1)).toBeUndefined();
  });

  it("preserva avisos e erros do renderer", () => {
    expect(rendererConsoleMethod(2)).toBe("warn");
    expect(rendererConsoleMethod(3)).toBe("error");
  });

  it("ignora níveis desconhecidos", () => {
    expect(rendererConsoleMethod(-1)).toBeUndefined();
    expect(rendererConsoleMethod(4)).toBeUndefined();
  });
});
