import { NextResponse } from "next/server";

import { isAuthorizedVaultRequestAsync } from "./auth";
import { parseJsonObject, readTrimmedString } from "../../lib/server/request-validation";
import {
  deleteVaultSlot,
  listVaultSlots,
  updateVaultSlotMetadata,
  upsertVaultSlot,
  VaultCorruptError,
  VaultTimeoutError,
  VaultUnavailableError,
  VaultValidationError,
} from "../../lib/server/vault";

export const runtime = "nodejs";

function unauthorizedVaultResponse(): NextResponse {
  return NextResponse.json({ detail: "Vault authentication required." }, { status: 401 });
}

function vaultErrorResponse(
  error: unknown,
  fallbackMessage: string,
  fallbackStatus = 400,
): NextResponse {
  if (error instanceof VaultValidationError) {
    return NextResponse.json({ detail: error.message }, { status: 400 });
  }
  if (error instanceof VaultTimeoutError) {
    return NextResponse.json({ detail: "Vault service timed out." }, { status: 504 });
  }
  if (error instanceof VaultUnavailableError) {
    return NextResponse.json({ detail: "Vault service is unavailable." }, { status: 502 });
  }
  if (error instanceof VaultCorruptError) {
    return NextResponse.json({ detail: "Local vault storage is unreadable." }, { status: 500 });
  }
  return NextResponse.json({ detail: fallbackMessage }, { status: fallbackStatus });
}

export async function GET(request: Request) {
  if (!(await isAuthorizedVaultRequestAsync(request))) {
    return unauthorizedVaultResponse();
  }
  try {
    return NextResponse.json({ slots: await listVaultSlots() });
  } catch (error) {
    return vaultErrorResponse(error, "Unable to read vault records.", 500);
  }
}

export async function POST(request: Request) {
  if (!(await isAuthorizedVaultRequestAsync(request))) {
    return unauthorizedVaultResponse();
  }
  try {
    const payload = await parseJsonObject(request);
    if (!payload) {
      return NextResponse.json({ detail: "Invalid JSON payload." }, { status: 400 });
    }
    const slotId = readTrimmedString(payload, "slot_id");
    const provider = readTrimmedString(payload, "provider");
    const model = readTrimmedString(payload, "model");
    const secret = readTrimmedString(payload, "secret");
    if (!slotId || !provider || !secret) {
      return NextResponse.json(
        { detail: "slot_id, provider, and secret are required." },
        { status: 400 },
      );
    }
    const saved = await upsertVaultSlot(slotId, provider, secret, model);
    return NextResponse.json({ slot: saved });
  } catch (error) {
    return vaultErrorResponse(error, "Unable to write vault record.", 400);
  }
}

export async function PATCH(request: Request) {
  if (!(await isAuthorizedVaultRequestAsync(request))) {
    return unauthorizedVaultResponse();
  }
  try {
    const payload = await parseJsonObject(request);
    if (!payload) {
      return NextResponse.json({ detail: "Invalid JSON payload." }, { status: 400 });
    }
    const slotId = readTrimmedString(payload, "slot_id");
    const provider = readTrimmedString(payload, "provider");
    const model = readTrimmedString(payload, "model");
    if (!slotId || !provider) {
      return NextResponse.json(
        { detail: "slot_id and provider are required." },
        { status: 400 },
      );
    }
    const saved = await updateVaultSlotMetadata(slotId, provider, model);
    return NextResponse.json({ slot: saved });
  } catch (error) {
    return vaultErrorResponse(error, "Unable to update vault metadata.", 400);
  }
}

export async function DELETE(request: Request) {
  if (!(await isAuthorizedVaultRequestAsync(request))) {
    return unauthorizedVaultResponse();
  }
  try {
    const payload = await parseJsonObject(request);
    if (!payload) {
      return NextResponse.json({ detail: "Invalid JSON payload." }, { status: 400 });
    }
    const slotId = readTrimmedString(payload, "slot_id");
    if (!slotId) {
      return NextResponse.json({ detail: "slot_id is required." }, { status: 400 });
    }
    const removed = await deleteVaultSlot(slotId);
    return NextResponse.json({ removed });
  } catch (error) {
    return vaultErrorResponse(error, "Unable to delete vault record.", 400);
  }
}
