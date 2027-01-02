/**
 * 7D — App version & opt-in read-only release check IPC handlers.
 *
 * Automatic background downloads and auto-installs remain intentionally
 * disabled. Updates are installed manually via the Windows installer (NSIS).
 * Operators may explicitly invoke `UPDATER_CHECK_RELEASE` to perform a single,
 * read-only metadata lookup against GitHub Releases.
 */

import { createHash, timingSafeEqual } from "node:crypto";
import { createReadStream } from "node:fs";
import { app, ipcMain } from "electron";
import { IPC_CHANNELS, type ReleaseCheckResult } from "../app/lib/electron-bridge";
import { classifyNavigationUrl } from "./security";

export const GITHUB_LATEST_RELEASE_API_URL =
  "https://api.github.com/repos/kherrera6219/theFactory/releases/latest";

export const ALLOWED_RELEASE_URL_PREFIX =
  "https://github.com/kherrera6219/theFactory/releases/";

export const RELEASE_CHECK_TIMEOUT_MS = 5_000;

interface ParsedSemver {
  major: number;
  minor: number;
  patch: number;
  prerelease: string[] | null;
  normalized: string;
}

const SEMVER_RE =
  /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?$/;

const NUMERIC_IDENT_RE = /^\d+$/;

function parseSemver(raw: string): ParsedSemver | null {
  if (typeof raw !== "string") return null;
  const trimmed = raw.trim().replace(/^[vV]/, "");
  // SemVer 2.0.0 §10: build metadata MUST be ignored when determining precedence.
  const withoutBuild = trimmed.split("+", 1)[0] ?? "";
  const match = SEMVER_RE.exec(withoutBuild);
  if (!match) return null;

  const major = Number(match[1]);
  const minor = Number(match[2]);
  const patch = Number(match[3]);
  if (!Number.isSafeInteger(major) || !Number.isSafeInteger(minor) || !Number.isSafeInteger(patch)) {
    return null;
  }
  const prerelease = match[4] ? match[4].split(".") : null;
  return {
    major,
    minor,
    patch,
    prerelease,
    normalized: match[4] ? `${major}.${minor}.${patch}-${match[4]}` : `${major}.${minor}.${patch}`,
  };
}

/**
 * Pure SemVer 2.0.0 comparator.
 *
 * Returns:
 * - `-1` when `current` is older than `latest` (update available)
 * - `0` when equal or when either tag is malformed/unparseable
 * - `1` when `current` is newer than `latest`
 */
export function compareSemver(current: string, latest: string): number {
  const a = parseSemver(current);
  const b = parseSemver(latest);
  if (!a || !b) return 0;

  if (a.major !== b.major) return a.major < b.major ? -1 : 1;
  if (a.minor !== b.minor) return a.minor < b.minor ? -1 : 1;
  if (a.patch !== b.patch) return a.patch < b.patch ? -1 : 1;

  // Release versions have higher precedence than pre-release versions.
  if (a.prerelease === null && b.prerelease === null) return 0;
  if (a.prerelease === null) return 1;
  if (b.prerelease === null) return -1;

  const len = Math.max(a.prerelease.length, b.prerelease.length);
  for (let i = 0; i < len; i += 1) {
    const idA = a.prerelease[i];
    const idB = b.prerelease[i];
    if (idA === undefined) return -1;
    if (idB === undefined) return 1;
    if (idA === idB) continue;

    const numA = NUMERIC_IDENT_RE.test(idA);
    const numB = NUMERIC_IDENT_RE.test(idB);
    if (numA && numB) {
      const nA = Number(idA);
      const nB = Number(idB);
      if (nA !== nB) return nA < nB ? -1 : 1;
      continue;
    }
    // Numeric identifiers always have lower precedence than non-numeric identifiers.
    if (numA) return -1;
    if (numB) return 1;
    return idA < idB ? -1 : 1;
  }

  return 0;
}

function sanitizeReleaseUrl(rawUrl: unknown): string | null {
  if (typeof rawUrl !== "string") return null;
  const trimmed = rawUrl.trim();
  if (!trimmed.startsWith(ALLOWED_RELEASE_URL_PREFIX)) return null;
  try {
    const parsed = new URL(trimmed);
    if (
      parsed.protocol !== "https:" ||
      parsed.hostname !== "github.com" ||
      parsed.username !== "" ||
      parsed.password !== "" ||
      !parsed.pathname.startsWith("/kherrera6219/theFactory/releases/")
    ) {
      return null;
    }
    return parsed.toString();
  } catch {
    return null;
  }
}

function sanitizeUserAgentVersion(version: string): string {
  const cleaned = version.trim().replace(/[^0-9A-Za-z.+-]/g, "");
  return cleaned || "0.0.0";
}

interface GitHubReleasePayload {
  tag_name?: unknown;
  html_url?: unknown;
  draft?: unknown;
  prerelease?: unknown;
}

/**
 * Performs an opt-in, read-only check against GitHub Releases.
 * Never downloads binaries or performs automatic installation.
 */
export async function checkLatestRelease(
  currentVersion: string,
  fetchImpl: typeof fetch = fetch,
  timeoutMs: number = RELEASE_CHECK_TIMEOUT_MS,
): Promise<ReleaseCheckResult> {
  const checkedAt = new Date().toISOString();
  const safeCurrent = typeof currentVersion === "string" ? currentVersion.trim() : "";

  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  let response: Response;
  try {
    response = await fetchImpl(GITHUB_LATEST_RELEASE_API_URL, {
      method: "GET",
      headers: {
        Accept: "application/vnd.github+json",
        "User-Agent": `theFactory-Mission-Control/${sanitizeUserAgentVersion(safeCurrent)}`,
        "X-GitHub-Api-Version": "2022-11-28",
      },
      signal: controller.signal,
    });
  } catch (err) {
    clearTimeout(timer);
    const isAbort =
      (err instanceof Error && err.name === "AbortError") ||
      (typeof err === "object" && err !== null && "name" in err && err.name === "AbortError") ||
      controller.signal.aborted;
    return {
      currentVersion: safeCurrent,
      latestVersion: null,
      updateAvailable: false,
      releaseUrl: null,
      checkedAt,
      error: isAbort
        ? "Release check timed out."
        : err instanceof Error && err.message
          ? `Unable to check for releases: ${err.message}`
          : "Unable to check for releases.",
    };
  } finally {
    clearTimeout(timer);
  }

  if (!response.ok) {
    const rateLimitRemaining = response.headers?.get?.("x-ratelimit-remaining");
    const isRateLimited = response.status === 429 || (response.status === 403 && rateLimitRemaining === "0");
    let error: string;
    if (isRateLimited) {
      error = "GitHub API rate limit exceeded. Try again later.";
    } else if (response.status === 404) {
      error = "No published release found.";
    } else {
      error = `GitHub release check failed (HTTP ${response.status}).`;
    }
    return {
      currentVersion: safeCurrent,
      latestVersion: null,
      updateAvailable: false,
      releaseUrl: null,
      checkedAt,
      error,
    };
  }

  let payload: GitHubReleasePayload;
  try {
    const raw = (await response.json()) as unknown;
    if (!raw || typeof raw !== "object" || Array.isArray(raw)) {
      throw new Error("Unexpected JSON payload");
    }
    payload = raw as GitHubReleasePayload;
  } catch {
    return {
      currentVersion: safeCurrent,
      latestVersion: null,
      updateAvailable: false,
      releaseUrl: null,
      checkedAt,
      error: "Invalid release metadata received from GitHub.",
    };
  }

  const rawTag = typeof payload.tag_name === "string" ? payload.tag_name.trim() : "";
  const parsedLatest = parseSemver(rawTag);
  if (!parsedLatest) {
    return {
      currentVersion: safeCurrent,
      latestVersion: null,
      updateAvailable: false,
      releaseUrl: null,
      checkedAt,
      error: "Malformed release version tag returned by GitHub.",
    };
  }

  const hasRawUrl = typeof payload.html_url === "string" && payload.html_url.trim().length > 0;
  const releaseUrl = sanitizeReleaseUrl(payload.html_url);
  const urlRejected = hasRawUrl && releaseUrl === null;

  const isPrereleaseOrDraft =
    payload.draft === true || payload.prerelease === true || parsedLatest.prerelease !== null;

  const parsedCurrent = parseSemver(safeCurrent);
  const isNewer =
    parsedCurrent !== null &&
    !isPrereleaseOrDraft &&
    !urlRejected &&
    compareSemver(parsedCurrent.normalized, parsedLatest.normalized) < 0;

  return {
    currentVersion: safeCurrent,
    latestVersion: parsedLatest.normalized,
    updateAvailable: isNewer,
    releaseUrl,
    checkedAt,
    ...(urlRejected ? { error: "Untrusted release URL rejected." } : {}),
  };
}

const SHA256_HEX_RE = /^[0-9a-f]{64}$/i;

export interface ReleaseSha256Verification {
  valid: boolean;
  actualSha256: string;
  expectedSha256: string;
}

/**
 * Parse a `SHA256SUMS.txt` style checksums manifest and return the 64-hex
 * SHA-256 digest for `targetFilename`, or null if not found/malformed.
 */
export function parseChecksumsManifest(
  manifestText: string,
  targetFilename: string,
): string | null {
  const normalizedTarget = targetFilename.trim().replace(/^\.?[\\/]+/, "");
  if (!manifestText || !normalizedTarget) return null;
  for (const rawLine of manifestText.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line || line.startsWith("#")) continue;
    const match = /^([0-9a-fA-F]{64})\s+\*?(.+)$/.exec(line);
    if (!match) continue;
    const candidateName = match[2].trim().replace(/^\.?[\\/]+/, "");
    if (candidateName === normalizedTarget) {
      return match[1].toLowerCase();
    }
  }
  return null;
}

/**
 * Verify a manually downloaded installer artifact against a published SHA-256
 * hex digest using streaming hashing and constant-time comparison.
 */
export async function verifyReleaseSha256(
  filePath: string,
  expectedSha256: string,
): Promise<ReleaseSha256Verification> {
  const normalizedExpected = expectedSha256.trim().toLowerCase();
  if (!SHA256_HEX_RE.test(normalizedExpected)) {
    throw new Error("Expected SHA-256 digest must be 64 hexadecimal characters.");
  }

  const actualSha256 = await new Promise<string>((resolve, reject) => {
    const hash = createHash("sha256");
    const stream = createReadStream(filePath);
    stream.on("data", (chunk) => hash.update(chunk));
    stream.on("error", (err) => reject(err));
    stream.on("end", () => resolve(hash.digest("hex").toLowerCase()));
  });

  const valid = timingSafeEqual(
    Buffer.from(actualSha256, "utf8"),
    Buffer.from(normalizedExpected, "utf8"),
  );
  return { valid, actualSha256, expectedSha256: normalizedExpected };
}

type UpdaterSenderEvent = {
  senderFrame?: { url?: string } | null;
  sender?: { mainFrame?: { url?: string } | null } | null;
};

function isUpdaterSenderTrusted(
  event: UpdaterSenderEvent | undefined,
  allowedOrigin: string | null | undefined,
): boolean {
  if (!event || typeof event !== "object" || !event.senderFrame) return false;
  if (event.sender?.mainFrame && event.senderFrame !== event.sender.mainFrame) return false;
  const rawUrl = typeof event.senderFrame.url === "string" ? event.senderFrame.url.trim() : "";
  const normalizedAllowed = typeof allowedOrigin === "string" ? allowedOrigin.trim() : "";
  if (!rawUrl || !normalizedAllowed) return false;
  let parsed: URL;
  let allowed: URL;
  try {
    parsed = new URL(rawUrl);
    allowed = new URL(normalizedAllowed);
  } catch {
    return false;
  }
  if (allowed.protocol !== "http:" && allowed.protocol !== "https:") return false;
  if (parsed.username !== "" || parsed.password !== "") return false;
  if (allowed.username !== "" || allowed.password !== "") return false;
  if (parsed.origin === "null" || allowed.origin === "null") return false;
  if (
    parsed.protocol !== allowed.protocol ||
    parsed.hostname !== allowed.hostname ||
    parsed.port !== allowed.port
  ) {
    return false;
  }
  try {
    const decoded = decodeURIComponent(parsed.pathname)
      .replace(/\\/g, "/")
      .replace(/\/+/g, "/")
      .toLowerCase();
    if (decoded === "/api/local/preview" || decoded.startsWith("/api/local/preview/")) {
      return false;
    }
  } catch {
    return false;
  }
  return classifyNavigationUrl(rawUrl, normalizedAllowed) === "allow-internal";
}

export function setupUpdater(getAllowedOrigin?: () => string | null): void {
  const isTrusted = (event: UpdaterSenderEvent | undefined): boolean =>
    !getAllowedOrigin || isUpdaterSenderTrusted(event, getAllowedOrigin());

  ipcMain.handle(IPC_CHANNELS.UPDATER_GET_VERSION, (event) => {
    if (!isTrusted(event)) return null;
    return app.getVersion();
  });
  ipcMain.handle(IPC_CHANNELS.UPDATER_CHECK_RELEASE, (event) => {
    if (!isTrusted(event)) return null;
    return checkLatestRelease(app.getVersion());
  });
}
