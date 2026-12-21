// Generated from protocol/vectora/v1.schema.json. Do not edit.
import { z } from "zod";

export interface Capability {
  id: string;
  implemented: boolean;
  installed: boolean | null;
  configured: boolean | null;
  authorized: boolean | null;
}

export const CapabilitySchema = z
  .object({
    id: z.string(),
    implemented: z.boolean(),
    installed: z.boolean().nullable(),
    configured: z.boolean().nullable(),
    authorized: z.boolean().nullable(),
  })
  .strict();

export interface Capabilities {
  protocol_version: "1";
  backend: "python" | "rust";
  capabilities: Array<Capability>;
}

export const CapabilitiesSchema = z
  .object({
    protocol_version: z.enum(["1"]),
    backend: z.enum(["python", "rust"]),
    capabilities: z.array(CapabilitySchema),
  })
  .strict();

export interface EngineContract {
  id: string;
  version: string;
}

export const EngineContractSchema = z
  .object({
    id: z.string(),
    version: z.string(),
  })
  .strict();

export interface EngineContracts {
  engine_version: string | null;
  contracts: Array<EngineContract>;
}

export const EngineContractsSchema = z
  .object({
    engine_version: z.string().nullable(),
    contracts: z.array(EngineContractSchema),
  })
  .strict();
