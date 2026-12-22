import { describe, expect, it } from "vitest";

import {
  assertOnboardingBackupCategories,
  isOnboardingBackupPath,
} from "../backup-validation.js";

describe("validação de backup do onboarding", () => {
  it("aceita somente categorias de dados permitidas", () => {
    expect(
      assertOnboardingBackupCategories(["workspaces", "memories"]),
    ).toEqual(["workspaces", "memories"]);
  });

  it.each([
    null,
    undefined,
    [],
    ["database"],
    ["memories", "database"],
    ["arbitrary"],
    ["memories", "memories"],
    "memories",
  ])("recusa categorias fora da allowlist: %j", (categories) => {
    expect(() => assertOnboardingBackupCategories(categories)).toThrow();
  });

  it("aceita ZIP e recusa o legado gzip", () => {
    expect(isOnboardingBackupPath("/tmp/backup.zip")).toBe(true);
    expect(isOnboardingBackupPath("/tmp/backup.ZIP")).toBe(true);
    expect(isOnboardingBackupPath("/tmp/backup.db.gz")).toBe(false);
  });
});
