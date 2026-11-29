import { describe, expect, it } from "vitest";
import {
  addSandboxTable,
  DEFAULT_SANDBOX_TOML,
  hasSandboxTable,
} from "../sandbox-config";

describe("configuração do sandbox no vectora.toml", () => {
  it("acrescenta [sandbox] sem apagar outras configurações do workspace", () => {
    const existing = '[workspace]\nname = "teste"\n';
    const result = addSandboxTable(existing);

    expect(result).toContain(existing);
    expect(result).toContain(DEFAULT_SANDBOX_TOML);
  });

  it("não duplica [sandbox] se a tabela já existir", () => {
    const existing =
      '[workspace]\nname = "teste"\n\n[sandbox]\nenabled = false\n';

    expect(hasSandboxTable(existing)).toBe(true);
    expect(addSandboxTable(existing)).toBe(existing);
  });

  it("não confunde uma tabela filha com [sandbox]", () => {
    const existing = '[[sandbox.credential_bindings]]\nname = "local"\n';

    expect(hasSandboxTable(existing)).toBe(false);
    expect(addSandboxTable(existing)).toContain("[sandbox]\nenabled = true");
  });
});
