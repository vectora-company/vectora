import { useQuery } from "@tanstack/react-query";
import { CapabilitiesSchema } from "@/lib/contracts/protocol-v1";

export async function fetchProtocolCapabilities(signal?: AbortSignal) {
  const response = await fetch("/protocol/capabilities", {
    credentials: "include",
    signal,
  });
  if (!response.ok) {
    throw new Error(`Protocol discovery failed (${response.status})`);
  }
  return CapabilitiesSchema.parse(await response.json());
}

export function useProtocolCapabilities(userId: string | null) {
  return useQuery({
    queryKey: ["protocol-capabilities", userId],
    queryFn: ({ signal }) => fetchProtocolCapabilities(signal),
    enabled: Boolean(userId),
  });
}

export function capabilityImplemented(
  capabilities: ReturnType<typeof CapabilitiesSchema.parse> | undefined,
  id: string,
): boolean | undefined {
  return capabilities?.capabilities.find((entry) => entry.id === id)
    ?.implemented;
}

/**
 * Availability for enabling UI: the capability must be implemented and must
 * not be explicitly unconfigured or unauthorized. A null state means the
 * backend did not resolve it per request, so it does not block on its own;
 * the owning service still authorizes each operation.
 */
export function capabilityAvailable(
  capabilities: ReturnType<typeof CapabilitiesSchema.parse> | undefined,
  id: string,
): boolean | undefined {
  const entry = capabilities?.capabilities.find((item) => item.id === id);
  if (!entry) return undefined;
  return (
    entry.implemented &&
    entry.configured !== false &&
    entry.authorized !== false
  );
}
