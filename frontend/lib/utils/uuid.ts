/**
 * UUID seguro em qualquer contexto.
 *
 * `crypto.randomUUID()` exige Secure Context (HTTPS ou `localhost`). Em
 * cenários comuns da Vectora (acesso via IP da LAN ou Tailscale por HTTP),
 * Firefox/Zen disparam `TypeError: crypto.randomUUID is not a function`.
 * Nesses casos o UUID v4 vem de `crypto.getRandomValues`, disponível também
 * em contextos inseguros.
 */
export function safeRandomUUID(): string {
  if (
    typeof crypto !== "undefined" &&
    typeof crypto.randomUUID === "function"
  ) {
    return crypto.randomUUID();
  }
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  // Marca versão (4) e variante (10xx) conforme RFC 4122.
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join(
    "",
  );
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}
