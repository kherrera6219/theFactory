// @vitest-environment node
import { createHash } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

const handleMock = vi.fn();
const getVersionMock = vi.fn(() => "2.6.0");

vi.mock("electron", () => ({
  app: { getVersion: () => getVersionMock() },
  ipcMain: { handle: (...args: unknown[]) => handleMock(...args) },
}));

import { IPC_CHANNELS } from "../app/lib/electron-bridge";
import {
  ALLOWED_RELEASE_URL_PREFIX,
  GITHUB_LATEST_RELEASE_API_URL,
  checkLatestRelease,
  compareSemver,
  parseChecksumsManifest,
  setupUpdater,
  verifyReleaseSha256,
} from "./updater";

function jsonResponse(
  body: unknown,
  init: { status?: number; headers?: Record<string, string> } = {},
): Response {
  return new Response(JSON.stringify(body), {
    status: init.status ?? 200,
    headers: { "content-type": "application/json", ...(init.headers ?? {}) },
  });
}

afterEach(() => {
  vi.clearAllMocks();
  vi.useRealTimers();
});

describe("compareSemver", () => {
  it("orders newer, equal, and older stable versions", () => {
    expect(compareSemver("2.6.0", "2.7.0")).toBe(-1);
    expect(compareSemver("2.6.0", "2.6.1")).toBe(-1);
    expect(compareSemver("2.6.0", "3.0.0")).toBe(-1);
    expect(compareSemver("v2.6.0", "v2.6.0")).toBe(0);
    expect(compareSemver("2.6.0+build.1", "2.6.0+build.2")).toBe(0);
    expect(compareSemver("2.7.0", "2.6.0")).toBe(1);
    expect(compareSemver("2.6.10", "2.6.2")).toBe(1);
  });

  it("handles prerelease precedence and malformed tags safely", () => {
    expect(compareSemver("2.6.0-rc.1", "2.6.0")).toBe(-1);
    expect(compareSemver("2.6.0", "2.6.0-rc.1")).toBe(1);
    expect(compareSemver("2.6.0-alpha.1", "2.6.0-alpha.2")).toBe(-1);
    expect(compareSemver("2.6.0-alpha.2", "2.6.0-beta.1")).toBe(-1);
    expect(compareSemver("2.6.0", "not-a-version")).toBe(0);
    expect(compareSemver("bad", "2.7.0")).toBe(0);
    expect(compareSemver("2.6.0", "v02.7.0")).toBe(0);
  });
});

describe("checkLatestRelease", () => {
  it("detects a newer stable release and validates headers + release URL", async () => {
    const fetchMock = vi.fn<typeof fetch>(async () =>
      jsonResponse({
        tag_name: "v2.7.0",
        html_url: `${ALLOWED_RELEASE_URL_PREFIX}tag/v2.7.0`,
        draft: false,
        prerelease: false,
      }),
    );

    const result = await checkLatestRelease("2.6.0", fetchMock);

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe(GITHUB_LATEST_RELEASE_API_URL);
    expect(init?.method).toBe("GET");
    const headers = init?.headers as Record<string, string>;
    expect(headers["User-Agent"]).toBe("theFactory-Mission-Control/2.6.0");
    expect(init?.signal).toBeInstanceOf(AbortSignal);

    expect(result.currentVersion).toBe("2.6.0");
    expect(result.latestVersion).toBe("2.7.0");
    expect(result.updateAvailable).toBe(true);
    expect(result.releaseUrl).toBe("https://github.com/kherrera6219/theFactory/releases/tag/v2.7.0");
    expect(result.error).toBeUndefined();
    expect(Date.parse(result.checkedAt)).not.toBeNaN();
  });

  it("reports no update when current version equals or exceeds latest release", async () => {
    const fetchEqual = vi.fn<typeof fetch>(async () =>
      jsonResponse({
        tag_name: "v2.6.0",
        html_url: `${ALLOWED_RELEASE_URL_PREFIX}tag/v2.6.0`,
      }),
    );
    const equalResult = await checkLatestRelease("2.6.0", fetchEqual);
    expect(equalResult.updateAvailable).toBe(false);
    expect(equalResult.latestVersion).toBe("2.6.0");
    expect(equalResult.error).toBeUndefined();

    const fetchOlder = vi.fn<typeof fetch>(async () =>
      jsonResponse({
        tag_name: "v2.5.0",
        html_url: `${ALLOWED_RELEASE_URL_PREFIX}tag/v2.5.0`,
      }),
    );
    const olderResult = await checkLatestRelease("2.6.0", fetchOlder);
    expect(olderResult.updateAvailable).toBe(false);
    expect(olderResult.latestVersion).toBe("2.5.0");
    expect(olderResult.error).toBeUndefined();
  });

  it("suppresses prerelease tags and rejects malformed release tags", async () => {
    const fetchPrerelease = vi.fn<typeof fetch>(async () =>
      jsonResponse({
        tag_name: "v2.7.0-rc.1",
        html_url: `${ALLOWED_RELEASE_URL_PREFIX}tag/v2.7.0-rc.1`,
        prerelease: true,
      }),
    );
    const preResult = await checkLatestRelease("2.6.0", fetchPrerelease);
    expect(preResult.latestVersion).toBe("2.7.0-rc.1");
    expect(preResult.updateAvailable).toBe(false);
    expect(preResult.error).toBeUndefined();

    const fetchMalformed = vi.fn<typeof fetch>(async () =>
      jsonResponse({
        tag_name: "nightly-latest",
        html_url: `${ALLOWED_RELEASE_URL_PREFIX}tag/nightly-latest`,
      }),
    );
    const malformedResult = await checkLatestRelease("2.6.0", fetchMalformed);
    expect(malformedResult.latestVersion).toBeNull();
    expect(malformedResult.updateAvailable).toBe(false);
    expect(malformedResult.releaseUrl).toBeNull();
    expect(malformedResult.error).toMatch(/malformed/i);
  });

  it("rejects spoofed, non-HTTPS, and path-traversal release URLs", async () => {
    const spoofedUrls = [
      "https://evil.example/kherrera6219/theFactory/releases/tag/v2.7.0",
      "https://github.com.evil.example/kherrera6219/theFactory/releases/tag/v2.7.0",
      "http://github.com/kherrera6219/theFactory/releases/tag/v2.7.0",
      "https://github.com/kherrera6219/theFactory/releases/../../attacker/evil/releases/tag/v2.7.0",
      "javascript:alert(1)",
    ];

    for (const badUrl of spoofedUrls) {
      const fetchMock = vi.fn<typeof fetch>(async () =>
        jsonResponse({
          tag_name: "v2.7.0",
          html_url: badUrl,
        }),
      );
      const result = await checkLatestRelease("2.6.0", fetchMock);
      expect(result.releaseUrl).toBeNull();
      expect(result.updateAvailable).toBe(false);
      expect(result.error).toMatch(/untrusted release url/i);
    }
  });

  it("handles HTTP errors, rate limits, offline failures, and abort timeouts gracefully", async () => {
    const fetchRateLimited = vi.fn<typeof fetch>(async () =>
      jsonResponse(
        { message: "API rate limit exceeded" },
        { status: 403, headers: { "x-ratelimit-remaining": "0" } },
      ),
    );
    const rateResult = await checkLatestRelease("2.6.0", fetchRateLimited);
    expect(rateResult.updateAvailable).toBe(false);
    expect(rateResult.latestVersion).toBeNull();
    expect(rateResult.releaseUrl).toBeNull();
    expect(rateResult.error).toMatch(/rate limit/i);

    const fetchServerError = vi.fn<typeof fetch>(async () =>
      jsonResponse({ message: "Service Unavailable" }, { status: 503 }),
    );
    const httpErrResult = await checkLatestRelease("2.6.0", fetchServerError);
    expect(httpErrResult.updateAvailable).toBe(false);
    expect(httpErrResult.error).toContain("HTTP 503");

    const fetchOffline = vi.fn<typeof fetch>(async () => {
      throw new Error("ENOTFOUND api.github.com");
    });
    const offlineResult = await checkLatestRelease("2.6.0", fetchOffline);
    expect(offlineResult.updateAvailable).toBe(false);
    expect(offlineResult.releaseUrl).toBeNull();
    expect(offlineResult.error).toContain("ENOTFOUND");

    const fetchHanging = vi.fn<typeof fetch>(
      (_input, init) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener("abort", () => {
            const abortErr = new Error("The operation was aborted.");
            abortErr.name = "AbortError";
            reject(abortErr);
          });
        }),
    );
    const timeoutResult = await checkLatestRelease("2.6.0", fetchHanging, 20);
    expect(timeoutResult.updateAvailable).toBe(false);
    expect(timeoutResult.latestVersion).toBeNull();
    expect(timeoutResult.releaseUrl).toBeNull();
    expect(timeoutResult.error).toMatch(/timed out/i);
  });
});

describe("setupUpdater", () => {
  it("registers version and opt-in release check IPC handlers without background polling", () => {
    const globalFetchSpy = vi.spyOn(globalThis, "fetch");
    setupUpdater();

    const registeredChannels = handleMock.mock.calls.map(([channel]) => channel);
    expect(registeredChannels).toContain(IPC_CHANNELS.UPDATER_GET_VERSION);
    expect(registeredChannels).toContain(IPC_CHANNELS.UPDATER_CHECK_RELEASE);
    expect(globalFetchSpy).not.toHaveBeenCalled();

    const versionHandler = handleMock.mock.calls.find(
      ([channel]) => channel === IPC_CHANNELS.UPDATER_GET_VERSION,
    )?.[1] as (() => string) | undefined;
    expect(versionHandler?.()).toBe("2.6.0");
  });

  it("rejects untrusted sender origins when getAllowedOrigin is supplied", async () => {
    const globalFetchSpy = vi.spyOn(globalThis, "fetch");
    let allowedOrigin: string | null = "http://127.0.0.1:3100";
    try {
      setupUpdater(() => allowedOrigin);

      const versionHandler = handleMock.mock.calls.find(
        ([channel]) => channel === IPC_CHANNELS.UPDATER_GET_VERSION,
      )?.[1] as ((event?: unknown) => string | null) | undefined;
      const checkHandler = handleMock.mock.calls.find(
        ([channel]) => channel === IPC_CHANNELS.UPDATER_CHECK_RELEASE,
      )?.[1] as ((event?: unknown) => unknown) | undefined;

      const trustedFrame = { url: "http://127.0.0.1:3100/settings" };
      expect(versionHandler?.({ senderFrame: trustedFrame, sender: { mainFrame: trustedFrame } })).toBe(
        "2.6.0",
      );

      const untrustedEvents: unknown[] = [
        undefined,
        {},
        { senderFrame: { url: "https://evil.example/" } },
        { senderFrame: { url: "http://127.0.0.1:3101/" } },
        { senderFrame: { url: "http://user:pass@127.0.0.1:3100/settings" } },
        { senderFrame: { url: "http://127.0.0.1:3100/api/local/preview/index.html" } },
        { senderFrame: { url: "http://127.0.0.1:3100/api/local/%70review/index.html" } },
        {
          senderFrame: { url: "http://127.0.0.1:3100/settings" },
          sender: { mainFrame: { url: "http://127.0.0.1:3100/" } },
        },
      ];

      for (const event of untrustedEvents) {
        expect(versionHandler?.(event)).toBeNull();
        expect(await checkHandler?.(event)).toBeNull();
      }

      allowedOrigin = null;
      expect(
        versionHandler?.({ senderFrame: trustedFrame, sender: { mainFrame: trustedFrame } }),
      ).toBeNull();
      expect(
        await checkHandler?.({ senderFrame: trustedFrame, sender: { mainFrame: trustedFrame } }),
      ).toBeNull();

      expect(globalFetchSpy).not.toHaveBeenCalled();
    } finally {
      globalFetchSpy.mockRestore();
    }
  });
});

describe("parseChecksumsManifest and verifyReleaseSha256", () => {
  it("parses SHA256SUMS manifests and verifies installer SHA-256 digests", async () => {
    const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "tf-updater-sha-"));
    const installerPath = path.join(tmpDir, "theFactory-MissionControl-Setup-3.0.0.exe");
    const payload = Buffer.from("installer-binary-payload-v3.0.0", "utf8");
    fs.writeFileSync(installerPath, payload);
    const expected = createHash("sha256").update(payload).digest("hex");

    try {
      const manifest = [
        "# Release checksums",
        `${expected}  *theFactory-MissionControl-Setup-3.0.0.exe`,
        `${"0".repeat(64)}  other-file.zip`,
      ].join("\n");

      expect(
        parseChecksumsManifest(manifest, "theFactory-MissionControl-Setup-3.0.0.exe"),
      ).toBe(expected);
      expect(parseChecksumsManifest(manifest, "missing.exe")).toBeNull();
      expect(parseChecksumsManifest("", "theFactory-MissionControl-Setup-3.0.0.exe")).toBeNull();

      const validResult = await verifyReleaseSha256(installerPath, expected.toUpperCase());
      expect(validResult).toEqual({
        valid: true,
        actualSha256: expected,
        expectedSha256: expected,
      });

      const mismatchResult = await verifyReleaseSha256(installerPath, "f".repeat(64));
      expect(mismatchResult.valid).toBe(false);

      await expect(verifyReleaseSha256(installerPath, "not-a-sha256")).rejects.toThrow(
        /64 hexadecimal/i,
      );
    } finally {
      fs.rmSync(tmpDir, { recursive: true, force: true });
    }
  });
});
