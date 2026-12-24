import { readFile } from "node:fs/promises";
import path from "node:path";

import { NextRequest, NextResponse } from "next/server";

import {
  getValidPreviewSession,
  mimeTypeForPreviewAsset,
  resolvePreviewAssetPath,
  rewritePreviewHtml,
} from "../../../../_lib/preview-sessions";

export const runtime = "nodejs";

const PREVIEW_CSP =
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
    try {
      const out = esbuild.buildSync({
        entryPoints: [filePath],
        bundle: true,
        write: false,
        format: "esm",
        platform: "browser",
        target: "es2022",
        absWorkingDir: serveRoot,
        loader: {
          ".css": "empty",
          ".svg": "dataurl",
          ".png": "dataurl",
          ".jpg": "dataurl",
          ".jpeg": "dataurl",
          ".webp": "dataurl",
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

export async function GET(
  _request: NextRequest,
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
      const html = await readFile(resolved.filePath, "utf8");
      const basePrefix = `/api/local/preview/${session.token}/${encodeURIComponent(session.missionId)}`;
      const rewritten = rewritePreviewHtml(html, basePrefix);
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
