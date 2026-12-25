export type VaultSlotRecord = {
  slot_id: string;
  provider: string;
  model?: string;
  status: "set" | "expiring" | "expired" | "missing";
  last_rotated_at: string | null;
  masked_preview: string | null;
  expires_at: string | null;
  ttl_seconds: number | null;
  rotation_due: boolean;
};

export type VaultListResponse = {
  slots?: VaultSlotRecord[];
};

export type VaultMutationResponse = {
  detail?: string;
};

export type VaultTestResponse = {
  unavailable?: boolean;
  valid?: boolean;
  reason?: string;
  detail?: string;
  live_checked?: boolean;
};

export type SlotRow = {
  slotId: string;
  provider: string;
  model: string;
  title: string;
  status: "set" | "expiring" | "expired" | "missing" | "loading";
  lastRotatedAt: string | null;
  maskedPreview: string | null;
  expiresAt: string | null;
  rotationDue: boolean;
};

export const AGENT_SLOT_PATTERN = /^AGENT-.+-API-KEY$/i;

export function describeVaultStatus(status: SlotRow["status"]): string {
  if (status === "loading") return "Checking…";
  if (status === "expiring") return "Expiring";
  if (status === "expired") return "Expired";
  if (status === "set") return "Set";
  return "Missing";
}

export function vaultStatusTone(status: SlotRow["status"]): "healthy" | "warning" | "critical" | "neutral" {
  if (status === "loading") return "neutral";
  if (status === "set") return "healthy";
  if (status === "expiring") return "warning";
  if (status === "expired") return "critical";
  return "critical";
}
