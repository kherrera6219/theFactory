import "server-only";

import { createCipheriv, createDecipheriv, randomBytes } from "node:crypto";

import type { EncryptedBlob } from "./vault-shared";

// ─── AES-256-GCM encryption ───────────────────────────────────────────────────

export function encryptSecret(plaintext: string, keyHex: string): EncryptedBlob {
  const key = Buffer.from(keyHex, "hex"); // 32 bytes
  const iv = randomBytes(12); // 96-bit IV — GCM recommended size
  const cipher = createCipheriv("aes-256-gcm", key, iv);
  const ciphertext = Buffer.concat([cipher.update(plaintext, "utf8"), cipher.final()]);
  return {
    iv: iv.toString("hex"),
    authTag: cipher.getAuthTag().toString("hex"),
    ciphertext: ciphertext.toString("hex"),
  };
}

export function decryptSecret(blob: EncryptedBlob, keyHex: string): string {
  const key = Buffer.from(keyHex, "hex");
  const decipher = createDecipheriv("aes-256-gcm", key, Buffer.from(blob.iv, "hex"));
  decipher.setAuthTag(Buffer.from(blob.authTag, "hex"));
  const plaintext = Buffer.concat([
    decipher.update(Buffer.from(blob.ciphertext, "hex")),
    decipher.final(),
  ]);
  return plaintext.toString("utf8");
}
