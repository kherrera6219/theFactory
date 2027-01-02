import { realpathSync } from "node:fs";
import { readFile } from "node:fs/promises";
import path from "node:path";

import { NextRequest, NextResponse } from "next/server";

import {
  hostnameOf,
  parseAllowedHosts,
} from "../../../../../../lib/server/request-origin-guard";
import {
  BRIDGE_NONCE_RE,
  PREVIEW_INSPECTOR_ASSET_NAME,
  buildPreviewInspectorBridgeScript,
  validatePreviewTargetOrigin,
} from "../../../../_lib/preview-inspector-bridge";
import {
  getValidPreviewSession,
  mimeTypeForPreviewAsset,
  resolvePreviewAssetPath,
  rewritePreviewHtml,
} from "../../../../_lib/preview-sessions";

export const runtime = "nodejs";

const PREVIEW_CSP =
  "sandbox allow-scripts allow-forms allow-pointer-lock allow-modals; " +
  "default-src 'self' 'unsafe-inline' 'unsafe-eval' data: blob:; " +
  "script-src 'self' 'unsafe-inline' 'unsafe-eval' blob:; " +
  "style-src 'self' 'unsafe-inline'; " +
  "img-src 'self' data: blob:; " +
  "font-src 'self' data:; " +
  "media-src 'self' data: blob:; " +
  "connect-src 'self' data: blob:; " +
  "object-src 'none'; " +
  "frame-ancestors 'self';";

const TS_EXTS = new Set([".ts", ".tsx", ".jsx"]);

async function bundleTsModuleForPreview(
  filePath: string,
  serveRoot: string,
  ext: string,
): Promise<string | null> {
  try {
    const esbuild = await import("esbuild");
    const realRoot = realpathSync(path.resolve(serveRoot));
    const isWithinPreviewRoot = (candidatePath: string): boolean => {
      try {
        const realFile = realpathSync(candidatePath);
        const rel = path.relative(realRoot, realFile);
        return rel === "" || (!rel.startsWith("..") && !path.isAbsolute(rel));
      } catch {
        return false;
      }
    };
    const previewPlugin = {
      name: "preview-css-and-containment",
      setup(build: import("esbuild").PluginBuild) {
        build.onLoad({ filter: /.*/, namespace: "file" }, (args) => {
          if (!isWithinPreviewRoot(args.path)) {
            return { errors: [{ text: "Preview import escapes mission output root." }] };
          }
          return null;
        });
        build.onLoad({ filter: /\.css$/i, namespace: "file" }, async (args) => {
          if (!isWithinPreviewRoot(args.path)) {
            return { errors: [{ text: "CSS import escapes preview root." }] };
          }
          const css = await readFile(args.path, "utf8");
          return {
            contents:
              `(() => { if (typeof document === "undefined") return; ` +
              `const s = document.createElement("style"); ` +
              `s.setAttribute("data-preview-css", ${JSON.stringify(path.basename(args.path))}); ` +
              `s.textContent = ${JSON.stringify(css)}; ` +
              `document.head.appendChild(s); })();`,
            loader: "js",
          };
        });
      },
    };
    try {
      const out = await esbuild.build({
        entryPoints: [filePath],
        bundle: true,
        write: false,
        format: "esm",
        platform: "browser",
        target: "es2022",
        absWorkingDir: serveRoot,
        plugins: [previewPlugin],
        loader: {
          ".svg": "dataurl",
          ".png": "dataurl",
          ".jpg": "dataurl",
          ".jpeg": "dataurl",
          ".webp": "dataurl",
          ".gif": "dataurl",
          ".woff2": "dataurl",
        },
        logLevel: "silent",
      });
      const text = out.outputFiles?.[0]?.text;
      if (text) return text;
    } catch {
      const raw = await readFile(filePath, "utf8");
      const loader = ext === ".tsx" ? "tsx" : ext === ".jsx" ? "jsx" : "ts";
      const transformed = esbuild.transformSync(raw, {
        loader,
        format: "esm",
        target: "es2022",
        sourcefile: path.basename(filePath),
      });
      if (transformed.code) return transformed.code;
    }
  } catch {
    return null;
  }
  return null;
}

const LOOPBACK_HOSTNAMES = new Set(["localhost", "127.0.0.1", "[::1]", "::1"]);

function resolveInspectorTargetOrigin(request: NextRequest): string | null {
  let parsed: URL;
  try {
    parsed = new URL(request.url);
  } catch {
    return null;
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    return null;
  }
  if (parsed.username || parsed.password || parsed.origin === "null") {
    return null;
  }
  const allowedHosts = parseAllowedHosts(process.env.MISSION_CONTROL_ALLOWED_HOSTS);
  const urlHostname = hostnameOf(parsed.host);
  const urlHostIsLoopback = LOOPBACK_HOSTNAMES.has(urlHostname);
  if (!urlHostIsLoopback && !allowedHosts.has(urlHostname)) {
    return null;
  }

  const hostHeader = request.headers.get("host")?.trim().toLowerCase();
  if (!hostHeader) {
    try {
      return validatePreviewTargetOrigin(parsed.origin);
    } catch {
      return null;
    }
  }

  const headerHostname = hostnameOf(hostHeader);
  const headerIsLoopback = LOOPBACK_HOSTNAMES.has(headerHostname);
  if (!headerIsLoopback && !allowedHosts.has(headerHostname)) {
    return null;
  }

  let candidate: URL;
  try {
    candidate = new URL(`${parsed.protocol}//${hostHeader}`);
  } catch {
    return null;
  }
  if (candidate.port !== parsed.port) {
    return null;
  }
  // Allow loopback aliases (Next.js NextRequest normalizes 127.0.0.1 to localhost),
  // but require exact host match for non-loopback allow-listed hosts.
  if (!(urlHostIsLoopback && headerIsLoopback) && hostHeader !== parsed.host.toLowerCase()) {
    return null;
  }
  try {
    return validatePreviewTargetOrigin(candidate.origin);
  } catch {
    return null;
  }
}

export async function GET(
  request: NextRequest,
  context: { params: Promise<{ token: string; missionId: string; asset?: string[] }> },
) {
  const { token, missionId, asset } = await context.params;
  const session = getValidPreviewSession(token, missionId);
  if (!session) {
    return NextResponse.json({ error: "Preview session not found or expired." }, { status: 404 });
  }

  const segments =
    Array.isArray(asset) && asset.length > 0
      ? asset
      : [session.entryFile || "index.html"];

  if (segments.length === 1 && segments[0] === PREVIEW_INSPECTOR_ASSET_NAME) {
    const nonce = (request.nextUrl.searchParams.get("nonce") ?? "").trim().toLowerCase();
    if (!BRIDGE_NONCE_RE.test(nonce)) {
      return NextResponse.json({ error: "Invalid preview bridge nonce." }, { status: 400 });
    }
    const targetOrigin = resolveInspectorTargetOrigin(request);
    if (!targetOrigin) {
      return NextResponse.json({ error: "Untrusted preview inspector origin." }, { status: 403 });
    }
    return new NextResponse(buildPreviewInspectorBridgeScript(nonce, targetOrigin), {
      status: 200,
      headers: {
        "Content-Type": "application/javascript; charset=utf-8",
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "SAMEORIGIN",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": PREVIEW_CSP,
      },
    });
  }

  const resolved = resolvePreviewAssetPath(session.serveRoot, segments);
  if (!resolved.ok) {
    return NextResponse.json({ error: resolved.error }, { status: resolved.status });
  }

  try {
    const ext = path.extname(resolved.filePath).toLowerCase();
    const contentType = mimeTypeForPreviewAsset(resolved.filePath);
    const headers: Record<string, string> = {
      "Content-Type": contentType,
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
      "X-Frame-Options": "SAMEORIGIN",
      "Referrer-Policy": "no-referrer",
      "Access-Control-Allow-Origin": "*",
      "Content-Security-Policy": PREVIEW_CSP,
    };

    if (ext === ".html" || ext === ".htm") {
      const fetchDest = request.headers.get("sec-fetch-dest")?.toLowerCase();
      if (fetchDest !== "iframe") {
        return NextResponse.json(
          { error: "Preview HTML must be loaded inside a sandboxed iframe." },
          { status: 403 },
        );
      }
      const html = await readFile(resolved.filePath, "utf8");
      const basePrefix = `/api/local/preview/${session.token}/${encodeURIComponent(session.missionId)}`;
      const inspectorEnabled = request.nextUrl.searchParams.get("__tf_inspector") === "1";
      const bridgeNonce = (request.nextUrl.searchParams.get("__tf_nonce") ?? "").trim().toLowerCase();
      const rewritten = rewritePreviewHtml(html, basePrefix, {
        inspectorEnabled,
        bridgeNonce,
      });
      return new NextResponse(rewritten, { status: 200, headers });
    }

    if (TS_EXTS.has(ext)) {
      const bundled = await bundleTsModuleForPreview(resolved.filePath, session.serveRoot, ext);
      if (bundled !== null) {
        return new NextResponse(bundled, { status: 200, headers });
      }
      return NextResponse.json({ error: "Unable to transpile TypeScript preview module." }, { status: 500 });
    }

    const bytes = await readFile(resolved.filePath);
    return new NextResponse(bytes, { status: 200, headers });
  } catch {
    return NextResponse.json({ error: "Unable to read preview asset." }, { status: 500 });
  }
}
