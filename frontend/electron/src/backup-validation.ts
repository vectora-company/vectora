import path from "node:path";

const ONBOARDING_BACKUP_CATEGORIES = [
  "workspaces",
  "threads",
  "memories",
  "artifacts",
] as const;

export type OnboardingBackupCategory =
  (typeof ONBOARDING_BACKUP_CATEGORIES)[number];

const ALLOWED_CATEGORIES = new Set<string>(ONBOARDING_BACKUP_CATEGORIES);

/** O onboarding importa dados selecionados, nunca o banco de identidade. */
export function assertOnboardingBackupCategories(
  categories: unknown,
): OnboardingBackupCategory[] {
  if (!Array.isArray(categories) || categories.length === 0) {
    throw new Error("Selecione ao menos uma categoria de backup permitida.");
  }
  const validated: OnboardingBackupCategory[] = [];
  for (const category of categories) {
    if (typeof category !== "string" || !ALLOWED_CATEGORIES.has(category)) {
      throw new Error("Categoria de backup não permitida no onboarding.");
    }
    if (validated.includes(category as OnboardingBackupCategory)) {
      throw new Error("Categorias de backup duplicadas não são permitidas.");
    }
    validated.push(category as OnboardingBackupCategory);
  }
  return validated;
}

/** O formato legado gzip fica fora do onboarding. */
export function isOnboardingBackupPath(archivePath: string): boolean {
  return path.extname(archivePath).toLowerCase() === ".zip";
}
