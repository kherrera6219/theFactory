// @vitest-environment node
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const vaultMock = vi.hoisted(() => ({
  getVaultSecret: vi.fn(),
  listVaultSlots: vi.fn(),
  upsertVaultSlot: vi.fn(),
  updateVaultSlotMetadata: vi.fn(),
  deleteVaultSlot: vi.fn(),
  VaultValidationError: class MockVaultValidationError extends Error {},
  VaultCorruptError: class MockVaultCorruptError extends Error {},
  VaultUnavailableError: class MockVaultUnavailableError extends Error {},
  VaultTimeoutError: class MockVaultTimeoutError extends Error {},
}));

vi.mock("../../lib/server/vault", () => vaultMock);

import {
  createOperatorSessionToken,
  OPERATOR_SESSION_COOKIE_NAME,
} from "../../lib/server/operator-session";
import { computeApprovalHmacDigest } from "../../lib/server/review-approvals";
import { POST as missionStatePost } from "../operator/mission-state/route";
import { DELETE as vaultDelete, PATCH as vaultPatch, POST as vaultPost } from "../vault/route";
import { POST as repoImportPost } from "./import/route";
import {
  archiveLooksLikeZip,
  isUploadedArchive,
  MAX_ARCHIVE_UPLOAD_BYTES,
  RepoZipRequestError,
  sanitizeDisplayName,
  stripZipExtension,
  uploadedArchiveBuffer,
} from "./upload";

function createStoredZip(entries: Array<{ name: string; content?: string | Buffer }>): Buffer {
  const localParts: Buffer[] = [];
  const centralParts: Buffer[] = [];
  let offset = 0;
  for (const entry of entries) {
    const fileName = Buffer.from(entry.name, "utf-8");
    const data = Buffer.isBuffer(entry.content)
      ? entry.content
      : Buffer.from(entry.content ?? "", "utf-8");
    let crc = 0xffffffff;
    for (const byte of data) {
      crc = (crc >>> 8) ^ CRC_TABLE[(crc ^ byte) & 0xff];
    }
    crc = (crc ^ 0xffffffff) >>> 0;

    const localHeader = Buffer.alloc(30);
    localHeader.writeUInt32LE(0x04034b50, 0);
    localHeader.writeUInt16LE(20, 4);
    localHeader.writeUInt32LE(crc, 14);
    localHeader.writeUInt32LE(data.length, 18);
    localHeader.writeUInt32LE(data.length, 22);
    localHeader.writeUInt16LE(fileName.length, 26);
    localParts.push(localHeader, fileName, data);

    const centralHeader = Buffer.alloc(46);
    centralHeader.writeUInt32LE(0x02014b50, 0);
    centralHeader.writeUInt16LE(20, 4);
    centralHeader.writeUInt16LE(20, 6);
    centralHeader.writeUInt32LE(crc, 16);
    centralHeader.writeUInt32LE(data.length, 20);
    centralHeader.writeUInt32LE(data.length, 24);
    centralHeader.writeUInt16LE(fileName.length, 28);
    centralHeader.writeUInt32LE(entry.name.endsWith("/") ? 0x10 : 0, 38);
    centralHeader.writeUInt32LE(offset, 42);
    centralParts.push(centralHeader, fileName);
    offset += localHeader.length + fileName.length + data.length;
  }
  const centralDirectory = Buffer.concat(centralParts);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(entries.length, 8);
  end.writeUInt16LE(entries.length, 10);
  end.writeUInt32LE(centralDirectory.length, 12);
  end.writeUInt32LE(offset, 16);
  return Buffer.concat([...localParts, centralDirectory, end]);
}

const CRC_TABLE = Array.from({ length: 256 }, (_, idx) => {
  let v = idx;
  for (let b = 0; b < 8; b += 1) v = v & 1 ? 0xedb88320 ^ (v >>> 1) : v >>> 1;
  return v >>> 0;
});

function formReq(formData: FormData): Request {
  return { headers: new Headers(), formData: async () => formData } as unknown as Request;
}

describe("repo import, upload, vault, verify, and mission-state coverage", () => {
  const savedEnv = { ...process.env };

  beforeEach(() => {
    process.env.MISSION_CONTROL_BYPASS_AUTH = "true";
    process.env.INTERNAL_SERVICE_API_KEY = "unit-internal-key";
    process.env.ORCHESTRATOR_INTERNAL_BASE_URL = "http://orchestrator.test:8101";
    process.env.APPROVAL_HMAC_SECRET = "approval-secret";
    vaultMock.getVaultSecret.mockReset();
    vaultMock.listVaultSlots.mockReset();
    vaultMock.upsertVaultSlot.mockReset();
    vaultMock.updateVaultSlotMetadata.mockReset();
    vaultMock.deleteVaultSlot.mockReset();
  });

  afterEach(() => {
    for (const key of Object.keys(process.env)) {
      if (!(key in savedEnv)) delete process.env[key];
    }
    Object.assign(process.env, savedEnv);
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    vi.resetModules();
  });

  describe("repo/upload helpers", () => {
    it("sanitizes display names, detects ZIP signatures, and enforces upload byte caps", async () => {
      expect(stripZipExtension("demo.ZIP")).toBe("demo");
      expect(sanitizeDisplayName("  my@repo__ .zip ")).toBe("my-repo");
      expect(sanitizeDisplayName("...---")).toBe("repository-archive");
      expect(isUploadedArchive(null)).toBe(false);
      expect(isUploadedArchive({ arrayBuffer: async () => new ArrayBuffer(0) })).toBe(true);

      expect(archiveLooksLikeZip(Buffer.from([0x50, 0x4b]))).toBe(false);
      for (const sig of [0x04034b50, 0x06054b50, 0x08074b50]) {
        const buf = Buffer.alloc(4);
        buf.writeUInt32LE(sig, 0);
        expect(archiveLooksLikeZip(buf)).toBe(true);
      }

      const oversizedHint = {
        size: MAX_ARCHIVE_UPLOAD_BYTES + 1,
        arrayBuffer: async () => new ArrayBuffer(0),
      };
      await expect(uploadedArchiveBuffer(oversizedHint)).rejects.toMatchObject({
        status: 413,
      });
      await expect(uploadedArchiveBuffer(oversizedHint)).rejects.toBeInstanceOf(
        RepoZipRequestError,
      );

      const okBuf = await uploadedArchiveBuffer({
        size: 3,
        arrayBuffer: async () => new Uint8Array(Buffer.from("abc")).buffer,
      });
      expect(okBuf.byteLength).toBe(3);
    });
  });

  describe("repo/import route branches", () => {
    it("validates JSON errors, invalid git URLs, long subdirectory, and upstream failures", async () => {
      const jsonPost = (body: unknown, raw?: string) =>
        repoImportPost(
          new Request("http://localhost/api/repo/import", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: raw ?? JSON.stringify(body),
          }),
        );

      expect((await jsonPost(null, "{bad")).status).toBe(400);
      expect((await jsonPost({})).status).toBe(400);
      expect((await jsonPost({ git_url: "--upload-pack=x" })).status).toBe(400);
      expect((await jsonPost({ git_url: "ext::sh -c id" })).status).toBe(400);
      expect((await jsonPost({ git_url: "ftp://example.com/repo.git" })).status).toBe(400);
      expect((await jsonPost({ git_url: "http://[::1" })).status).toBe(400);
      expect(
        (await jsonPost({ local_path: "C:/repo", subdirectory: "/" + "x".repeat(255) })).status,
      ).toBe(400);

      vi.stubGlobal("fetch", vi.fn().mockRejectedValueOnce(new TypeError("fetch failed")));
      expect((await jsonPost({ git_url: "https://example.com/repo.git" })).status).toBe(502);
    });

    it("handles multipart local_path/git_url imports and invalid formData", async () => {
      const badFormReq = {
        headers: new Headers(),
        formData: async () => {
          throw new Error("corrupt");
        },
      } as unknown as Request;
      expect((await repoImportPost(badFormReq)).status).toBe(400);

      const badSourceForm = new FormData();
      badSourceForm.set("git_url", "file:///etc/passwd");
      expect((await repoImportPost(formReq(badSourceForm))).status).toBe(400);

      const badSubdirForm = new FormData();
      badSubdirForm.set("local_path", "C:/repo");
      badSubdirForm.set("subdirectory", "/" + "a".repeat(260));
      expect((await repoImportPost(formReq(badSubdirForm))).status).toBe(400);

      const badRefForm = new FormData();
      badRefForm.set("local_path", "C:/repo");
      badRefForm.set("branch", "main;evil");
      expect((await repoImportPost(formReq(badRefForm))).status).toBe(400);

      const fetchMock = vi.fn().mockResolvedValueOnce(new Response("bad gateway", { status: 502 }));
      vi.stubGlobal("fetch", fetchMock);
      const okForm = new FormData();
      okForm.set("git_url", "https://example.com/demo.git");
      okForm.set("display_name", "Demo Repo");
      okForm.set("ref", "main");
      okForm.set("max_files", "50");
      const res = await repoImportPost(formReq(okForm));
      expect(res.status).toBe(502);
      await expect(res.json()).resolves.toEqual({ detail: "Orchestrator returned HTTP 502" });
    });

    it("handles ZIP validation failures and backend workspace sync success/fallback logs", async () => {
      const zipBuf = createStoredZip([
        { name: "app/main.py", content: "print('hi')\n" },
        { name: "app/big.py", content: "x".repeat(1_500_001) },
      ]);

      const nonZipExt = new FormData();
      nonZipExt.set("archive", new File([new Uint8Array(zipBuf)], "repo.tar"));
      expect((await repoImportPost(formReq(nonZipExt))).status).toBe(400);

      const longSub = new FormData();
      longSub.set("archive", new File([new Uint8Array(zipBuf)], "repo.zip"));
      longSub.set("subdirectory", "/" + "s".repeat(255));
      expect((await repoImportPost(formReq(longSub))).status).toBe(400);

      const corrupt = Buffer.alloc(12);
      corrupt.writeUInt32LE(0x04034b50, 0);
      const corruptForm = new FormData();
      corruptForm.set("archive", new File([corrupt], "corrupt.zip"));
      expect((await repoImportPost(formReq(corruptForm))).status).toBe(400);

      const oversizeArchive = {
        name: "huge.zip",
        size: MAX_ARCHIVE_UPLOAD_BYTES + 1,
        arrayBuffer: async () => new ArrayBuffer(0),
      };
      const oversizeReq = {
        headers: new Headers(),
        formData: async () => ({
          get: (key: string) => (key === "archive" ? oversizeArchive : null),
        }),
      } as unknown as Request;
      expect((await repoImportPost(oversizeReq)).status).toBe(413);

      const makeForm = () => {
        const fd = new FormData();
        fd.set("archive", new File([new Uint8Array(zipBuf)], "demo.zip"));
        return fd;
      };

      const fetchMock = vi
        .fn()
        .mockResolvedValueOnce(
          new Response(
            JSON.stringify({ repository: { workspace_id: "ws-sync-1", base_commit: "deadbeef" } }),
            { status: 200, headers: { "Content-Type": "application/json" } },
          ),
        )
        .mockResolvedValueOnce(new Response(JSON.stringify({ detail: "fail" }), { status: 500 }))
        .mockRejectedValueOnce(Object.assign(new Error("timed out"), { name: "AbortError" }))
        .mockRejectedValueOnce(new Error("ECONNREFUSED"));
      vi.stubGlobal("fetch", fetchMock);

      const synced = (await (await repoImportPost(formReq(makeForm()))).json()) as {
        repository: { workspace_id?: string; base_commit?: string };
        logs: string[];
      };
      expect(synced.repository.workspace_id).toBe("ws-sync-1");
      expect(synced.repository.base_commit).toBe("deadbeef");
      expect(synced.logs.some((l) => l.includes("Initialized Git-backed workspace ws-sync-1"))).toBe(
        true,
      );

      const httpFallback = (await (await repoImportPost(formReq(makeForm()))).json()) as {
        logs: string[];
      };
      expect(httpFallback.logs.some((l) => l.includes("returned HTTP 500"))).toBe(true);

      const timeoutFallback = (await (await repoImportPost(formReq(makeForm()))).json()) as {
        logs: string[];
      };
      expect(timeoutFallback.logs.some((l) => l.includes("request timed out"))).toBe(true);

      const netFallback = (await (await repoImportPost(formReq(makeForm()))).json()) as {
        logs: string[];
      };
      expect(netFallback.logs.some((l) => l.includes("upstream service unreachable"))).toBe(true);
    });
  });

  describe("vault route POST/PATCH/DELETE branches", () => {
    const req = (method: string, body?: unknown, raw?: string) =>
      new Request("http://127.0.0.1:3000/api/vault", {
        method,
        headers: { "Content-Type": "application/json" },
        body: raw ?? (body === undefined ? undefined : JSON.stringify(body)),
      });

    it("covers invalid JSON, missing fields, DELETE success, and fallback error responses", async () => {
      expect((await vaultPost(req("POST", null, "{bad"))).status).toBe(400);
      vaultMock.upsertVaultSlot.mockRejectedValueOnce(new Error("boom"));
      const postErr = await vaultPost(
        req("POST", { slot_id: "S1", provider: "openai", secret: "sk-123" }),
      );
      expect(postErr.status).toBe(400);
      expect(await postErr.json()).toEqual({ detail: "Unable to write vault record." });

      expect((await vaultPatch(req("PATCH", null, "{bad"))).status).toBe(400);
      expect((await vaultPatch(req("PATCH", { slot_id: "S1" }))).status).toBe(400);
      vaultMock.updateVaultSlotMetadata.mockRejectedValueOnce(new Error("boom"));
      const patchErr = await vaultPatch(req("PATCH", { slot_id: "S1", provider: "gemini" }));
      expect(patchErr.status).toBe(400);
      expect(await patchErr.json()).toEqual({ detail: "Unable to update vault metadata." });

      expect((await vaultDelete(req("DELETE", null, "{bad"))).status).toBe(400);
      expect((await vaultDelete(req("DELETE", {}))).status).toBe(400);
      vaultMock.deleteVaultSlot.mockResolvedValueOnce(true);
      const delOk = await vaultDelete(req("DELETE", { slot_id: "S1" }));
      expect(delOk.status).toBe(200);
      expect(await delOk.json()).toEqual({ removed: true });

      vaultMock.deleteVaultSlot.mockRejectedValueOnce(new Error("boom"));
      const delErr = await vaultDelete(req("DELETE", { slot_id: "S1" }));
      expect(delErr.status).toBe(400);
      expect(await delErr.json()).toEqual({ detail: "Unable to delete vault record." });
    });
  });

  describe("review/verify route branches", () => {
    const req = (body: unknown, raw?: string) =>
      new Request("http://localhost/api/review/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: raw ?? JSON.stringify(body),
      });

    it("covers missing API key, bad payloads, upstream errors, mismatch, bad HMAC, and network failure", async () => {
      vi.resetModules();
      delete process.env.INTERNAL_SERVICE_API_KEY;
      const { POST: verifyNoKey } = await import("../review/verify/route");
      expect((await verifyNoKey(req({}))).status).toBe(503);

      vi.resetModules();
      process.env.INTERNAL_SERVICE_API_KEY = "unit-internal-key";
      process.env.ORCHESTRATOR_INTERNAL_BASE_URL = "http://orchestrator.test:8101";
      process.env.APPROVAL_HMAC_SECRET = "approval-secret";
      const { POST: verifyWithKey } = await import("../review/verify/route");

      expect((await verifyWithKey(req(null, "{bad"))).status).toBe(400);
      expect((await verifyWithKey(req({ approval_id: "a1" }))).status).toBe(400);

      const baseBody = {
        scope: "repo",
        approval_id: "ap-1",
        fingerprint: "fp-1",
        receipt_digest: "dig-1",
      };
      const approvedAt = "2026-12-20T00:00:00.000Z";
      const validHmac = computeApprovalHmacDigest({
        scope: "repo",
        fingerprint: "fp-1",
        summary: "ok",
        approvedAt,
      });

      const fetchMock = vi
        .fn()
        .mockResolvedValueOnce(new Response("server crash", { status: 500 }))
        .mockResolvedValueOnce(new Response("not found text", { status: 404 }))
        .mockResolvedValueOnce(
          new Response(
            JSON.stringify({
              approval_id: "ap-1",
              scope: "builder",
              fingerprint: "fp-1",
              receipt_digest: "dig-1",
              summary: "ok",
              approved_at: approvedAt,
              hmac_digest: validHmac,
            }),
            { status: 200 },
          ),
        )
        .mockResolvedValueOnce(
          new Response(
            JSON.stringify({
              approval_id: "ap-1",
              scope: "repo",
              fingerprint: "fp-1",
              receipt_digest: "dig-1",
              summary: "ok",
              approved_at: approvedAt,
              hmac_digest: "bad-hmac",
            }),
            { status: 200 },
          ),
        )
        .mockRejectedValueOnce(new TypeError("fetch failed"));
      vi.stubGlobal("fetch", fetchMock);

      const r500 = await verifyWithKey(req(baseBody));
      expect(r500.status).toBe(500);
      await expect(r500.json()).resolves.toEqual({
        detail: "Unexpected review approval verification response.",
      });

      const r404 = await verifyWithKey(req(baseBody));
      expect(r404.status).toBe(404);
      await expect(r404.json()).resolves.toEqual({ detail: "not found text" });

      const rScopeMismatch = await verifyWithKey(req(baseBody));
      expect(rScopeMismatch.status).toBe(409);

      const rBadHmac = await verifyWithKey(req(baseBody));
      expect(rBadHmac.status).toBe(409);
      await expect(rBadHmac.json()).resolves.toMatchObject({
        valid: false,
        detail: "Review approval integrity validation failed.",
      });

      const rNet = await verifyWithKey(req(baseBody));
      expect(rNet.status).toBe(502);
    });
  });

  describe("operator/mission-state route branches", () => {
    it("covers invalid JSON, missing fields, missing key, non-JSON upstream errors, and exceptions", async () => {
      process.env.MISSION_CONTROL_ADMIN_KEY = "admin-key";
      process.env.MISSION_CONTROL_SESSION_SECRET = "session-key";
      const cookie = `${OPERATOR_SESSION_COOKIE_NAME}=${createOperatorSessionToken()}`;
      const makeReq = (body: unknown, raw?: string) =>
        new Request("http://localhost/api/operator/mission-state", {
          method: "POST",
          headers: { "Content-Type": "application/json", Cookie: cookie },
          body: raw ?? JSON.stringify(body),
        });

      expect((await missionStatePost(makeReq(null, "{bad"))).status).toBe(400);
      expect((await missionStatePost(makeReq({ mission_id: "m1" }))).status).toBe(400);

      vaultMock.getVaultSecret.mockResolvedValueOnce(null);
      delete process.env.INTERNAL_SERVICE_API_KEY;
      expect(
        (await missionStatePost(makeReq({ mission_id: "m1", new_state: "FAILED" }))).status,
      ).toBe(400);

      process.env.INTERNAL_SERVICE_API_KEY = "fallback-internal-key";
      vaultMock.getVaultSecret.mockResolvedValue(null);
      const fetchMock = vi
        .fn()
        .mockResolvedValueOnce(new Response("boom", { status: 500 }))
        .mockResolvedValueOnce(new Response("bad transition", { status: 409 }))
        .mockRejectedValueOnce(new TypeError("fetch failed"));
      vi.stubGlobal("fetch", fetchMock);

      const r500 = await missionStatePost(makeReq({ mission_id: "m1", new_state: "FAILED" }));
      expect(r500.status).toBe(500);
      await expect(r500.json()).resolves.toEqual({ detail: "Unexpected upstream response." });

      const r409 = await missionStatePost(makeReq({ mission_id: "m1", new_state: "FAILED" }));
      expect(r409.status).toBe(409);
      await expect(r409.json()).resolves.toEqual({ detail: "bad transition" });

      const rNet = await missionStatePost(makeReq({ mission_id: "m1", new_state: "FAILED" }));
      expect(rNet.status).toBe(502);

      vaultMock.getVaultSecret.mockRejectedValueOnce(new Error("vault exploded"));
      expect(
        (await missionStatePost(makeReq({ mission_id: "m1", new_state: "FAILED" }))).status,
      ).toBe(500);
    });
  });
});
