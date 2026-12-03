export const DEFAULT_SANDBOX_TOML = `[sandbox]
enabled = true
backend = "local"
`;

const SANDBOX_TABLE = /^\s*\[sandbox\]\s*(?:#.*)?$/m;

export function hasSandboxTable(content: string): boolean {
  return SANDBOX_TABLE.test(content);
}

export function addSandboxTable(content: string): string {
  if (hasSandboxTable(content)) return content;
  const separator =
    content.length > 0 && !content.endsWith("\n") ? "\n\n" : "\n";
  return `${content}${separator}${DEFAULT_SANDBOX_TOML}`;
}
