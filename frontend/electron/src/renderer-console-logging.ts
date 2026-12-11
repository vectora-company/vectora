/** Encaminha apenas avisos e erros do console do renderer ao processo principal. */
export function rendererConsoleMethod(
  level: number,
): "warn" | "error" | undefined {
  if (level === 2) return "warn";
  if (level === 3) return "error";
  return undefined;
}
