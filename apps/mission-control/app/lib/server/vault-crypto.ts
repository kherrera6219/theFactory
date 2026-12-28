import "server-only";

import { createCipheriv, createDecipheriv, randomBytes } from "node:crypto";

import type { EncryptedBlob } from "./vault-shared";

// ─── AES-256-GCM encryption ───────────────────────────────────────────────────

export function encryptSecret(plaintext: string, keyHex: string, aad?: string): EncryptedBlob {
  const key = Buffer.from(keyHex, "hex"); // 32 bytes
  const iv = randomBytes(12); // 96-bit IV — GCM recommended size
  const cipher = createCipheriv("aes-256-gcm", key, iv);
  const normalizedAad = aad?.trim() ?? "";
  if (normalizedAad) {
    cipher.setAAD(Buffer.from(normalizedAad, "utf8"));
  }
  const ciphertext = Buffer.concat([cipher.update(plaintext, "utf8"), cipher.final()]);
  return {
    iv: iv.toString("hex"),
    authTag: cipher.getAuthTag().toString("hex"),
    ciphertext: ciphertext.toString("hex"),
    ...(normalizedAad ? { aadBound: true } : {}),
  };
}

function decryptWithOptionalAad(blob: EncryptedBlob, key: Buffer, aad?: string): string {
  const decipher = createDecipheriv("aes-256-gcm", key, Buffer.from(blob.iv, "hex"));
  if (aad) {
    decipher.setAAD(Buffer.from(aad, "utf8"));
  }
  decipher.setAuthTag(Buffer.from(blob.authTag, "hex"));
  const plaintext = Buffer.concat([
    decipher.update(Buffer.from(blob.ciphertext, "hex")),
    decipher.final(),
  ]);
  return plaintext.toString("utf8");
}

export function decryptSecret(blob: EncryptedBlob, keyHex: string, aad?: string): string {
  const key = Buffer.from(keyHex, "hex");
  const normalizedAad = aad?.trim() ?? "";
  if (normalizedAad) {
    try {
      return decryptWithOptionalAad(blob, key, normalizedAad);
    } catch (error) {
      // Only fall back to legacy unauthenticated-AAD decryption for pre-AAD blobs.
      // Blobs explicitly tagged `aadBound: true` MUST fail closed on slot mismatch.
      if (blob.aadBound === true) {
        throw error;
      }
      return decryptWithOptionalAad(blob, key);
    }
  }
  return decryptWithOptionalAad(blob, key);
}
