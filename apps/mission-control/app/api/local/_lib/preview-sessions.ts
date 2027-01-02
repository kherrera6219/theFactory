import crypto from "node:crypto";
import { existsSync, readdirSync, realpathSync } from "node:fs";
import path from "node:path";

import { deleteKey, getKey, setExKey } from "../../../lib/server/shared-state-store";
import { resolveMissionOutputFolder, resolveRealOutputDirectory } from "./output-folders";

export const PREVIEW_TTL_MS = 15 * 60 * 1000;
export const MAX_ACTIVE_PREVIEW_SESSIONS = 4;

export const PREVIEW_TOKEN_RE = /^[a-f0-9]{64}$/;

export type PreviewMode = "web" | "non_ui";
export type PreviewSessionKind = "static" | "live_vm";

export type PreviewTargetInfo = {
  available: boolean;
  mode: PreviewMode;
  targetPath: string;
  serveRoot: string;
  entryFile: string | null;
  hasDistBuild: boolean;
  needsBuildHint: boolean;
};

export type PreviewSessionRecord = {
  sessionId: string;
  token: string;
  missionId: string;
  kind: PreviewSessionKind;
  mode: PreviewMode;
  serveRoot: string;
  entryFile: string | null;
  hasDistBuild: boolean;
  needsBuildHint: boolean;
  entryUrl: string | null;
  createdAt: number;
  expiresAt: number;
};

const GLOBAL_STORE_KEY = "__thefactory_preview_sessions__";

function getSessionStore(): Map<string, PreviewSessionRecord> {
  const g = globalThis as Record<string, unknown>;
  if (!(g[GLOBAL_STORE_KEY] instanceof Map)) {
    g[GLOBAL_STORE_KEY] = new Map<string, PreviewSessionRecord>();
  }
  return g[GLOBAL_STORE_KEY] as Map<string, PreviewSessionRecord>;
}

export function reapExpiredPreviewSessions(now = Date.now()): void {
  const store = getSessionStore();
  for (const [token, session] of store.entries()) {
    if (session.expiresAt <= now) {
      store.delete(token);
    }
  }
}

export function inspectMissionPreviewTarget(missionId: string): PreviewTargetInfo {
  const folder = resolveMissionOutputFolder(missionId);
  const { targetPath } = folder;
  const realTargetPath = resolveRealOutputDirectory(folder);
  if (!realTargetPath) {
    return {
      available: false,
      mode: "non_ui",
      targetPath,
      serveRoot: targetPath,
      entryFile: null,
      hasDistBuild: false,
      needsBuildHint: false,
    };
  }

  const distDir = path.join(realTargetPath, "dist");
  const distIndex = path.join(distDir, "index.html");
  if (existsSync(distIndex)) {
    try {
      const realDistDir = realpathSync(distDir);
      const distRel = path.relative(realTargetPath, realDistDir);
      if (distRel && !distRel.startsWith("..") && !path.isAbsolute(distRel)) {
        return {
          available: true,
          mode: "web",
          targetPath: realTargetPath,
          serveRoot: realDistDir,
          entryFile: "index.html",
          hasDistBuild: true,
          needsBuildHint: false,
        };
      }
    } catch {
      // Fall through if dist cannot be resolved safely.
    }
  }

  const rootIndex = path.join(realTargetPath, "index.html");
  let needsBuildHint = false;
  if (existsSync(rootIndex)) {
    const hasSrcDir = existsSync(path.join(realTargetPath, "src"));
    const hasPackageJson = existsSync(path.join(realTargetPath, "package.json"));
    needsBuildHint = hasSrcDir && hasPackageJson;
    return {
      available: true,
      mode: "web",
      targetPath: realTargetPath,
      serveRoot: realTargetPath,
      entryFile: "index.html",
      hasDistBuild: false,
      needsBuildHint,
    };
  }

  try {
    const entries = readdirSync(realTargetPath, { withFileTypes: true });
    const htmlEntry = entries.find(
      (entry) => entry.isFile() && /\.(?:html|htm)$/i.test(entry.name),
    );
    if (htmlEntry) {
      return {
        available: true,
        mode: "web",
        targetPath: realTargetPath,
        serveRoot: realTargetPath,
        entryFile: htmlEntry.name,
        hasDistBuild: false,
        needsBuildHint: false,
      };
    }
  } catch {
    // Fall through to non_ui target.
  }

  return {
    available: true,
    mode: "non_ui",
    targetPath: realTargetPath,
    serveRoot: realTargetPath,
    entryFile: null,
    hasDistBuild: false,
    needsBuildHint: false,
  };
}

export function startPreviewSession(missionId: string): PreviewSessionRecord | null {
  const target = inspectMissionPreviewTarget(missionId);
  if (!target.available) {
    return null;
  }

  const now = Date.now();
  reapExpiredPreviewSessions(now);
  const store = getSessionStore();

  // Revoke any existing session for this mission.
  for (const [existingToken, existing] of store.entries()) {
    if (existing.missionId === missionId) {
      store.delete(existingToken);
    }
  }

  // Evict oldest session(s) if at cap.
  if (store.size >= MAX_ACTIVE_PREVIEW_SESSIONS) {
    const sorted = Array.from(store.values()).sort((a, b) => a.createdAt - b.createdAt);
    while (store.size >= MAX_ACTIVE_PREVIEW_SESSIONS && sorted.length > 0) {
      const oldest = sorted.shift();
      if (oldest) store.delete(oldest.token);
    }
  }

  const token = crypto.randomBytes(32).toString("hex");
  const sessionId = `prev-${crypto.randomBytes(6).toString("hex")}`;
  const entryUrl =
    target.mode === "web" && target.entryFile
      ? `/api/local/preview/${token}/${encodeURIComponent(missionId)}/${encodeURIComponent(target.entryFile)}`
      : null;

  const session: PreviewSessionRecord = {
    sessionId,
    token,
    missionId,
    kind: "static",
    mode: target.mode,
    serveRoot: target.serveRoot,
    entryFile: target.entryFile,
    hasDistBuild: target.hasDistBuild,
    needsBuildHint: target.needsBuildHint,
    entryUrl,
    createdAt: now,
    expiresAt: now + PREVIEW_TTL_MS,
  };
  store.set(token, session);
  return session;
}

export function getValidPreviewSession(
  token: string,
  missionId: string,
): PreviewSessionRecord | null {
  const cleanToken = token.trim().toLowerCase();
  if (!PREVIEW_TOKEN_RE.test(cleanToken)) {
    return null;
  }
  const now = Date.now();
  reapExpiredPreviewSessions(now);
  const store = getSessionStore();
  const session = store.get(cleanToken);
  if (!session) {
    return null;
  }
  const providedBuf = Buffer.from(cleanToken, "hex");
  const expectedBuf = Buffer.from(session.token, "hex");
  if (
    providedBuf.length !== expectedBuf.length ||
    !crypto.timingSafeEqual(providedBuf, expectedBuf)
  ) {
    return null;
  }
  if (session.missionId !== missionId || session.expiresAt <= now) {
    return null;
  }
  session.expiresAt = now + PREVIEW_TTL_MS;
  return session;
}

export function getActivePreviewSessionForMission(missionId: string): PreviewSessionRecord | null {
  reapExpiredPreviewSessions();
  const store = getSessionStore();
  for (const session of store.values()) {
    if (session.missionId === missionId) {
      return session;
    }
  }
  return null;
}

export function stopPreviewSession(missionId: string): boolean {
  const store = getSessionStore();
  let stopped = false;
  for (const [token, session] of store.entries()) {
    if (session.missionId === missionId) {
      store.delete(token);
      stopped = true;
    }
  }
  return stopped;
}

export type SharedPreviewSessionMetadata = Omit<PreviewSessionRecord, "token" | "serveRoot">;

function previewSharedKey(token: string): string {
  return `mc:preview:${token}`;
}

export async function syncPreviewSessionToSharedStore(
  session: PreviewSessionRecord,
): Promise<boolean> {
  const cleanToken = session.token.trim().toLowerCase();
  if (!PREVIEW_TOKEN_RE.test(cleanToken)) {
    return false;
  }
  const ttlSec = Math.floor((session.expiresAt - Date.now()) / 1000);
  if (ttlSec <= 0) {
    return false;
  }
  const metadata: SharedPreviewSessionMetadata = {
    sessionId: session.sessionId,
    missionId: session.missionId,
    kind: session.kind,
    mode: session.mode,
    entryFile: session.entryFile,
    hasDistBuild: session.hasDistBuild,
    needsBuildHint: session.needsBuildHint,
    entryUrl: session.entryUrl,
    createdAt: session.createdAt,
    expiresAt: session.expiresAt,
  };
  return setExKey(previewSharedKey(cleanToken), JSON.stringify(metadata), ttlSec);
}

export async function lookupPreviewSessionFromSharedStore(
  token: string,
): Promise<SharedPreviewSessionMetadata | null> {
  const cleanToken = token.trim().toLowerCase();
  if (!PREVIEW_TOKEN_RE.test(cleanToken)) {
    return null;
  }
  const raw = await getKey(previewSharedKey(cleanToken));
  if (!raw) {
    return null;
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    return null;
  }
  if (!parsed || typeof parsed !== "object") {
    return null;
  }
  const record = parsed as Record<string, unknown>;
  if (
    typeof record.sessionId !== "string" ||
    typeof record.missionId !== "string" ||
    (record.kind !== "static" && record.kind !== "live_vm") ||
    (record.mode !== "web" && record.mode !== "non_ui") ||
    typeof record.expiresAt !== "number" ||
    !Number.isFinite(record.expiresAt) ||
    record.expiresAt <= Date.now() ||
    (record.createdAt !== undefined &&
      (typeof record.createdAt !== "number" || !Number.isFinite(record.createdAt)))
  ) {
    return null;
  }
  return {
    sessionId: record.sessionId,
    missionId: record.missionId,
    kind: record.kind,
    mode: record.mode,
    entryFile: typeof record.entryFile === "string" ? record.entryFile : null,
    hasDistBuild: Boolean(record.hasDistBuild),
    needsBuildHint: Boolean(record.needsBuildHint),
    entryUrl: typeof record.entryUrl === "string" ? record.entryUrl : null,
    createdAt: typeof record.createdAt === "number" ? record.createdAt : 0,
    expiresAt: record.expiresAt,
  };
}

export async function deletePreviewSessionFromSharedStore(token: string): Promise<void> {
  const cleanToken = token.trim().toLowerCase();
  if (!PREVIEW_TOKEN_RE.test(cleanToken)) {
    return;
  }
  await deleteKey(previewSharedKey(cleanToken));
}

export function clearAllPreviewSessionsForTest(): void {
  getSessionStore().clear();
}

export function resolvePreviewAssetPath(
  serveRoot: string,
  assetSegments: readonly string[],
): { ok: true; filePath: string } | { ok: false; status: number; error: string } {
  const cleanedSegments: string[] = [];
  for (const rawSeg of assetSegments) {
    if (rawSeg.includes("\0") || rawSeg.includes("\\") || rawSeg.includes("/")) {
      return { ok: false, status: 400, error: "Invalid asset path." };
    }
    const seg = rawSeg.trim();
    if (!seg || seg === ".") {
      continue;
    }
    if (seg === ".." || seg.startsWith(".")) {
      return { ok: false, status: 403, error: "Forbidden asset path." };
    }
    cleanedSegments.push(seg);
  }
  if (cleanedSegments.length === 0) {
    cleanedSegments.push("index.html");
  }

  const rootResolved = path.resolve(serveRoot);
  const candidate = path.resolve(rootResolved, ...cleanedSegments);
  const relative = path.relative(rootResolved, candidate);
  if (!relative || relative.startsWith("..") || path.isAbsolute(relative)) {
    return { ok: false, status: 403, error: "Asset escapes preview root." };
  }

  if (!existsSync(candidate)) {
    return { ok: false, status: 404, error: "Asset not found." };
  }

  try {
    const realRoot = realpathSync(rootResolved);
    const realFile = realpathSync(candidate);
    const realRel = path.relative(realRoot, realFile);
    if (!realRel || realRel.startsWith("..") || path.isAbsolute(realRel)) {
      return { ok: false, status: 403, error: "Asset escapes preview root." };
    }
    return { ok: true, filePath: realFile };
  } catch {
    return { ok: false, status: 404, error: "Asset not found." };
  }
}

const MIME_MAP: Record<string, string> = {
  ".html": "text/html; charset=utf-8",
  ".htm": "text/html; charset=utf-8",
  ".js": "application/javascript; charset=utf-8",
  ".mjs": "application/javascript; charset=utf-8",
  ".ts": "application/javascript; charset=utf-8",
  ".tsx": "application/javascript; charset=utf-8",
  ".jsx": "application/javascript; charset=utf-8",
  ".css": "text/css; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
  ".gif": "image/gif",
  ".woff2": "font/woff2",
  ".wav": "audio/wav",
  ".mp3": "audio/mpeg",
  ".ogg": "audio/ogg",
  ".wasm": "application/wasm",
  ".txt": "text/plain; charset=utf-8",
  ".map": "application/json; charset=utf-8",
};

export function mimeTypeForPreviewAsset(filePath: string): string {
  const ext = path.extname(filePath).toLowerCase();
  return MIME_MAP[ext] ?? "application/octet-stream";
}

import {
  BRIDGE_NONCE_RE,
  PREVIEW_INSPECTOR_ASSET_NAME,
} from "./preview-inspector-bridge";

const PREVIEW_CONSOLE_BRIDGE = `<script>(function(){try{function send(level,msg){try{window.parent.postMessage({source:'thefactory-preview',level:level,message:String(msg||'').slice(0,400),timestamp:Date.now()},'*');}catch(_){}}window.addEventListener('error',function(e){var t=e&&e.target;if(t&&t.tagName&&(t.src||t.href)){send('error','Failed to load <'+t.tagName.toLowerCase()+'>: '+(t.src||t.href));return;}send('error',e&&e.message?e.message:'Runtime error');},true);window.addEventListener('unhandledrejection',function(e){var r=e&&e.reason;send('error','Unhandled rejection: '+(r&&r.message?r.message:String(r)));});var origErr=console.error;console.error=function(){send('error',Array.prototype.slice.call(arguments).join(' '));if(origErr)origErr.apply(console,arguments);};var origWarn=console.warn;console.warn=function(){send('warn',Array.prototype.slice.call(arguments).join(' '));if(origWarn)origWarn.apply(console,arguments);};}catch(_){}})();</script>`;

export type RewritePreviewHtmlOptions = {
  inspectorEnabled?: boolean;
  bridgeNonce?: string | null;
};

export function rewritePreviewHtml(
  html: string,
  basePrefix: string,
  options?: RewritePreviewHtmlOptions,
): string {
  const normalizedBase = basePrefix.replace(/\/+$/, "");
  // Rewrite root-relative src="/..." and href="/..." (excluding protocol-relative "//").
  const rewritten = html.replace(
    /\b(src|href)=(["'])\/(?!\/)/gi,
    (_match, attr: string, quote: string) => `${attr}=${quote}${normalizedBase}/`,
  );
  const nonce = options?.bridgeNonce ?? "";
  const inspectorTag =
    options?.inspectorEnabled && BRIDGE_NONCE_RE.test(nonce)
      ? `<script src="${normalizedBase}/${PREVIEW_INSPECTOR_ASSET_NAME}?nonce=${nonce}"></script>`
      : "";
  const injectedScripts = `${PREVIEW_CONSOLE_BRIDGE}${inspectorTag}`;
  if (/<\/head\s*>/i.test(rewritten)) {
    return rewritten.replace(/<\/head\s*>/i, () => `${injectedScripts}</head>`);
  }
  return `${injectedScripts}${rewritten}`;
}
