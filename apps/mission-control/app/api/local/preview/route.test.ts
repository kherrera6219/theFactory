// @vitest-environment node
import { mkdirSync, mkdtempSync, rmSync, symlinkSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";

import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { clearLocalSharedStateForTest, setExKey } from "../../../lib/server/shared-state-store";
import { evaluateRequest } from "../../../lib/server/request-origin-guard";
import {
  clearAllPreviewSessionsForTest,
  deletePreviewSessionFromSharedStore,
  inspectMissionPreviewTarget,
  lookupPreviewSessionFromSharedStore,
  resolvePreviewAssetPath,
  rewritePreviewHtml,
  startPreviewSession,
  syncPreviewSessionToSharedStore,
} from "../_lib/preview-sessions";
import { DELETE, GET as GET_SESSION, POST } from "./route";
import { GET as GET_ASSET } from "./[token]/[missionId]/[[...asset]]/route";

describe("local preview session API & asset serving", () => {
  const prevOutputRoot = process.env.MISSION_OUTPUT_ROOT;
  const prevBypass = process.env.OPERATOR_SESSION_BYPASS;
  let tempRoot = "";
  const missionId = "mission-preview-test-1";

  beforeEach(() => {
    clearAllPreviewSessionsForTest();
    tempRoot = mkdtempSync(path.join(os.tmpdir(), "tf-preview-"));
    const distDir = path.join(tempRoot, missionId, "dist");
    mkdirSync(path.join(distDir, "assets"), { recursive: true });
    writeFileSync(
      path.join(distDir, "index.html"),
      '<!DOCTYPE html><html><head><script type="module" src="/assets/app.js"></script></head><body><div id="ok">Hi</div></body></html>',
      "utf8",
    );
    writeFileSync(path.join(distDir, "assets", "app.js"), "console.log('boot');", "utf8");
    writeFileSync(path.join(tempRoot, missionId, ".env"), "SECRET=nope", "utf8");
    process.env.MISSION_OUTPUT_ROOT = tempRoot;
    process.env.OPERATOR_SESSION_BYPASS = "true";
  });

  afterEach(() => {
    clearAllPreviewSessionsForTest();
    clearLocalSharedStateForTest();
    if (prevOutputRoot === undefined) delete process.env.MISSION_OUTPUT_ROOT;
    else process.env.MISSION_OUTPUT_ROOT = prevOutputRoot;
    if (prevBypass === undefined) delete process.env.OPERATOR_SESSION_BYPASS;
    else process.env.OPERATOR_SESSION_BYPASS = prevBypass;
    if (tempRoot) rmSync(tempRoot, { recursive: true, force: true });
  });

  it("starts, serves rewritten HTML/assets, blocks dotfiles/traversal, and revokes sessions", async () => {
    const startReq = new NextRequest("http://127.0.0.1:3100/api/local/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ missionId }),
    });
    const startRes = await POST(startReq);
    expect(startRes.status).toBe(200);
    const session = (await startRes.json()) as {
      sessionId: string;
      kind: string;
      mode: string;
      hasDistBuild: boolean;
      entryUrl: string;
    };
    expect(session.kind).toBe("static");
    expect(session.mode).toBe("web");
    expect(session.hasDistBuild).toBe(true);
    const match = session.entryUrl.match(/^\/api\/local\/preview\/([a-f0-9]{64})\/([^/]+)\/(.+)$/);
    expect(match).not.toBeNull();
    const token = match![1];

    // GET session status reports active session
    const statusRes = await GET_SESSION(
      new NextRequest(`http://127.0.0.1:3100/api/local/preview?missionId=${missionId}`),
    );
    expect(statusRes.status).toBe(200);
    const statusBody = (await statusRes.json()) as { active: { sessionId: string } | null };
    expect(statusBody.active?.sessionId).toBe(session.sessionId);

    // Asset route serves rewritten index.html with console bridge and sandboxed CSP for iframe requests
    const htmlRes = await GET_ASSET(
      new NextRequest(`http://127.0.0.1:3100${session.entryUrl}`, {
        headers: { "sec-fetch-dest": "iframe" },
      }),
      {
        params: Promise.resolve({ token, missionId, asset: ["index.html"] }),
      },
    );
    expect(htmlRes.status).toBe(200);
    expect(htmlRes.headers.get("content-type")).toContain("text/html");
    const csp = htmlRes.headers.get("content-security-policy") ?? "";
    expect(csp).toContain("sandbox allow-scripts allow-forms allow-pointer-lock allow-modals;");
    expect(csp).toContain("frame-ancestors 'self'");
    expect(htmlRes.headers.get("x-frame-options")).toBe("SAMEORIGIN");
    expect(htmlRes.headers.get("access-control-allow-origin")).toBe("*");
    const htmlText = await htmlRes.text();
    expect(htmlText).toContain(`/api/local/preview/${token}/${missionId}/assets/app.js`);
    expect(htmlText).toContain("thefactory-preview");

    // Rejects HTML preview responses when Sec-Fetch-Dest is document or missing
    const docHtmlRes = await GET_ASSET(
      new NextRequest(`http://127.0.0.1:3100${session.entryUrl}`, {
        headers: { "sec-fetch-dest": "document" },
      }),
      {
        params: Promise.resolve({ token, missionId, asset: ["index.html"] }),
      },
    );
    expect(docHtmlRes.status).toBe(403);

    const missingDestHtmlRes = await GET_ASSET(
      new NextRequest(`http://127.0.0.1:3100${session.entryUrl}`),
      {
        params: Promise.resolve({ token, missionId, asset: ["index.html"] }),
      },
    );
    expect(missingDestHtmlRes.status).toBe(403);

    // Transpiles & bundles TypeScript modules and CSS imports on the fly via esbuild
    const tsSrcDir = path.join(tempRoot, missionId, "dist", "src");
    mkdirSync(tsSrcDir, { recursive: true });
    writeFileSync(path.join(tsSrcDir, "styles.css"), ".hud { color: #22d3ee; }\n", "utf8");
    writeFileSync(path.join(tsSrcDir, "helper.ts"), "export const answer: number = 42;\n", "utf8");
    writeFileSync(
      path.join(tsSrcDir, "main.ts"),
      "import './styles.css';\nimport { answer } from './helper';\nconsole.log('ans', answer);\n",
      "utf8",
    );
    const tsRes = await GET_ASSET(
      new NextRequest(`http://127.0.0.1:3100/api/local/preview/${token}/${missionId}/src/main.ts`),
      { params: Promise.resolve({ token, missionId, asset: ["src", "main.ts"] }) },
    );
    expect(tsRes.status).toBe(200);
    expect(tsRes.headers.get("content-type")).toContain("application/javascript");
    const tsBody = await tsRes.text();
    expect(tsBody).toContain("42");
    expect(tsBody).not.toContain(": number");
    expect(tsBody).toContain('document.createElement("style")');
    expect(tsBody).toContain("#22d3ee");

    // Blocks CSS imports that escape preview serveRoot
    writeFileSync(
      path.join(tempRoot, missionId, "outside.css"),
      ".leak { content: 'SECRET_OUTSIDE_CSS_MARKER'; }\n",
      "utf8",
    );
    writeFileSync(
      path.join(tsSrcDir, "escape.ts"),
      "import '../../outside.css';\nexport const ok = true;\n",
      "utf8",
    );
    const escRes = await GET_ASSET(
      new NextRequest(`http://127.0.0.1:3100/api/local/preview/${token}/${missionId}/src/escape.ts`),
      { params: Promise.resolve({ token, missionId, asset: ["src", "escape.ts"] }) },
    );
    const escBody = await escRes.text();
    expect(escBody).not.toContain("SECRET_OUTSIDE_CSS_MARKER");

    // Serves bundled JS asset
    const jsRes = await GET_ASSET(
      new NextRequest(`http://127.0.0.1:3100/api/local/preview/${token}/${missionId}/assets/app.js`),
      { params: Promise.resolve({ token, missionId, asset: ["assets", "app.js"] }) },
    );
    expect(jsRes.status).toBe(200);
    expect(await jsRes.text()).toBe("console.log('boot');");

    // Blocks traversal and dotfiles
    const travRes = await GET_ASSET(
      new NextRequest(`http://127.0.0.1:3100/api/local/preview/${token}/${missionId}/../.env`),
      { params: Promise.resolve({ token, missionId, asset: ["..", ".env"] }) },
    );
    expect(travRes.status).toBe(403);

    const dotRes = await GET_ASSET(
      new NextRequest(`http://127.0.0.1:3100/api/local/preview/${token}/${missionId}/.env`),
      { params: Promise.resolve({ token, missionId, asset: [".env"] }) },
    );
    expect(dotRes.status).toBe(403);

    // Stops session -> subsequent read returns 404
    const delRes = await DELETE(
      new NextRequest(`http://127.0.0.1:3100/api/local/preview?missionId=${missionId}`, {
        method: "DELETE",
      }),
    );
    expect(delRes.status).toBe(200);
    const revokedRes = await GET_ASSET(new NextRequest(`http://127.0.0.1:3100${session.entryUrl}`), {
      params: Promise.resolve({ token, missionId, asset: ["index.html"] }),
    });
    expect(revokedRes.status).toBe(404);
  });

  it("origin guard allows GET only for valid 64-hex preview token paths from opaque iframe", () => {
    const token = "a".repeat(64);
    const env = { bypassActive: true, allowedHosts: new Set<string>() };
    const headers = new Headers({ host: "127.0.0.1:3100", "sec-fetch-site": "cross-site" });

    expect(
      evaluateRequest(
        { method: "GET", pathname: `/api/local/preview/${token}/mission-123/index.html`, headers },
        env,
      ).ok,
    ).toBe(true);

    // Non-GET or missing token stays refused
    expect(
      evaluateRequest(
        { method: "POST", pathname: `/api/local/preview/${token}/mission-123/index.html`, headers },
        env,
      ).ok,
    ).toBe(false);
    expect(
      evaluateRequest({ method: "POST", pathname: "/api/local/preview", headers }, env).ok,
    ).toBe(false);
    expect(
      evaluateRequest({ method: "GET", pathname: "/api/local/preview/not-a-token/mission-123", headers }, env).ok,
    ).toBe(false);
    expect(
      evaluateRequest({ method: "GET", pathname: "/api/vault", headers }, env).ok,
    ).toBe(false);
  });

  it("syncs, reads, and deletes non-sensitive preview session metadata via shared store", async () => {
    const session = startPreviewSession(missionId);
    expect(session).not.toBeNull();

    // Sync succeeds and stores metadata without token or serveRoot
    expect(await syncPreviewSessionToSharedStore(session!)).toBe(true);
    const loaded = await lookupPreviewSessionFromSharedStore(session!.token);
    expect(loaded).not.toBeNull();
    expect(loaded?.sessionId).toBe(session!.sessionId);
    expect(loaded?.kind).toBe("static");
    expect(loaded?.missionId).toBe(missionId);
    expect(loaded?.mode).toBe("web");
    expect("token" in (loaded as Record<string, unknown>)).toBe(false);
    expect("serveRoot" in (loaded as Record<string, unknown>)).toBe(false);

    // Invalid token or expired session rejected
    expect(await syncPreviewSessionToSharedStore({ ...session!, token: "bad-token" })).toBe(false);
    expect(await syncPreviewSessionToSharedStore({ ...session!, expiresAt: Date.now() - 1000 })).toBe(false);
    expect(await lookupPreviewSessionFromSharedStore("bad-token")).toBeNull();

    // Malformed / expired JSON in shared store rejected
    const badToken = "b".repeat(64);
    await setExKey(`mc:preview:${badToken}`, "{not-json", 60);
    expect(await lookupPreviewSessionFromSharedStore(badToken)).toBeNull();

    const expiredToken = "c".repeat(64);
    await setExKey(
      `mc:preview:${expiredToken}`,
      JSON.stringify({ sessionId: "prev-x", missionId, mode: "web", expiresAt: Date.now() - 10 }),
      60,
    );
    expect(await lookupPreviewSessionFromSharedStore(expiredToken)).toBeNull();

    // Delete removes metadata
    await deletePreviewSessionFromSharedStore("bad-token");
    await deletePreviewSessionFromSharedStore(session!.token);
    expect(await lookupPreviewSessionFromSharedStore(session!.token)).toBeNull();
  });

  it("rejects symlinked mission output directories and escaped dist subdirectories", () => {
    const outsideRoot = mkdtempSync(path.join(os.tmpdir(), "tf-preview-outside-"));
    try {
      mkdirSync(outsideRoot, { recursive: true });
      writeFileSync(path.join(outsideRoot, "index.html"), "<html>outside</html>", "utf8");

      const linkType = process.platform === "win32" ? "junction" : "dir";
      const symlinkMissionId = "mission-symlink-escape";
      symlinkSync(outsideRoot, path.join(tempRoot, symlinkMissionId), linkType);

      const escapedTarget = inspectMissionPreviewTarget(symlinkMissionId);
      expect(escapedTarget.available).toBe(false);
      expect(startPreviewSession(symlinkMissionId)).toBeNull();

      // Mission dir inside output root with a dist symlink escaping outside
      const distEscapeId = "mission-dist-escape";
      const distEscapeDir = path.join(tempRoot, distEscapeId);
      mkdirSync(distEscapeDir, { recursive: true });
      symlinkSync(outsideRoot, path.join(distEscapeDir, "dist"), linkType);

      const distEscapeTarget = inspectMissionPreviewTarget(distEscapeId);
      expect(distEscapeTarget.available).toBe(true);
      expect(distEscapeTarget.hasDistBuild).toBe(false);
      expect(distEscapeTarget.mode).toBe("non_ui");

      // Missing mission folder
      expect(inspectMissionPreviewTarget("mission-does-not-exist").available).toBe(false);

      // Root index.html with src + package.json sets needsBuildHint
      const rootAppId = "mission-root-app";
      const rootAppDir = path.join(tempRoot, rootAppId);
      mkdirSync(path.join(rootAppDir, "src"), { recursive: true });
      writeFileSync(path.join(rootAppDir, "index.html"), "<html>app</html>", "utf8");
      writeFileSync(path.join(rootAppDir, "package.json"), "{}", "utf8");
      expect(inspectMissionPreviewTarget(rootAppId)).toMatchObject({
        available: true,
        mode: "web",
        entryFile: "index.html",
        hasDistBuild: false,
        needsBuildHint: true,
      });

      // Standalone html entry without index.html
      const htmlOnlyId = "mission-html-only";
      const htmlOnlyDir = path.join(tempRoot, htmlOnlyId);
      mkdirSync(htmlOnlyDir, { recursive: true });
      writeFileSync(path.join(htmlOnlyDir, "demo.html"), "<html>demo</html>", "utf8");
      expect(inspectMissionPreviewTarget(htmlOnlyId)).toMatchObject({
        available: true,
        mode: "web",
        entryFile: "demo.html",
        hasDistBuild: false,
        needsBuildHint: false,
      });
    } finally {
      rmSync(outsideRoot, { recursive: true, force: true });
    }
  });

  it("returns 400 on JSON null/array bodies, blocks decoded slash dotfile segments, validates shared store kind/timestamps, and avoids $ replacement hazards", async () => {
    // POST JSON null / array -> 400 (not 500)
    for (const body of ["null", "[]", '"str"']) {
      const res = await POST(
        new NextRequest("http://127.0.0.1:3100/api/local/preview", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body,
        }),
      );
      expect(res.status).toBe(400);
    }

    // Decoded slash inside asset segment ("sub/.env") is rejected
    expect(resolvePreviewAssetPath(path.join(tempRoot, missionId, "dist"), ["sub/.env"])).toEqual({
      ok: false,
      status: 400,
      error: "Invalid asset path.",
    });

    // Unknown kind / non-finite createdAt in shared store are rejected
    const badKindTok = "d".repeat(64);
    await setExKey(
      `mc:preview:${badKindTok}`,
      JSON.stringify({
        sessionId: "prev-k",
        missionId,
        kind: "bogus",
        mode: "web",
        createdAt: Date.now(),
        expiresAt: Date.now() + 60_000,
      }),
      60,
    );
    expect(await lookupPreviewSessionFromSharedStore(badKindTok)).toBeNull();

    const missingKindTok = "e".repeat(64);
    await setExKey(
      `mc:preview:${missingKindTok}`,
      JSON.stringify({
        sessionId: "prev-m",
        missionId,
        mode: "web",
        createdAt: Date.now(),
        expiresAt: Date.now() + 60_000,
      }),
      60,
    );
    expect(await lookupPreviewSessionFromSharedStore(missingKindTok)).toBeNull();

    // rewritePreviewHtml preserves literal $& / $$ sequences in basePrefix
    const rewritten = rewritePreviewHtml(
      '<html><head></head><body><script src="/app.js"></script></body></html>',
      "/prefix/$&",
    );
    expect(rewritten).toContain('src="/prefix/$&/app.js"');

    // Inspector route rejects userinfo/path host header injection and accepts explicit :80/:443 on allowed hosts
    const session = startPreviewSession(missionId)!;
    const nonce = "0123456789abcdef0123456789abcdef";
    for (const badHost of [
      "127.0.0.1:3100@evil.example:3100",
      "[::1]@evil.example:3100",
      "127.0.0.1:3100/foo",
    ]) {
      const badHostRes = await GET_ASSET(
        new NextRequest(
          `http://127.0.0.1:3100/api/local/preview/${session.token}/${missionId}/__thefactory_inspector.js?nonce=${nonce}`,
          { headers: { host: badHost } },
        ),
        { params: Promise.resolve({ token: session.token, missionId, asset: ["__thefactory_inspector.js"] }) },
      );
      expect(badHostRes.status).toBe(403);
    }

    const prevAllowed = process.env.MISSION_CONTROL_ALLOWED_HOSTS;
    try {
      process.env.MISSION_CONTROL_ALLOWED_HOSTS = "factory.lan";
      const explicitPortRes = await GET_ASSET(
        new NextRequest(
          `http://factory.lan/api/local/preview/${session.token}/${missionId}/__thefactory_inspector.js?nonce=${nonce}`,
          { headers: { host: "factory.lan:80" } },
        ),
        { params: Promise.resolve({ token: session.token, missionId, asset: ["__thefactory_inspector.js"] }) },
      );
      expect(explicitPortRes.status).toBe(200);
    } finally {
      if (prevAllowed === undefined) delete process.env.MISSION_CONTROL_ALLOWED_HOSTS;
      else process.env.MISSION_CONTROL_ALLOWED_HOSTS = prevAllowed;
    }
  });
});
