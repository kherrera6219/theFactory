// @vitest-environment node
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";

import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { clearLocalSharedStateForTest } from "../../../lib/server/shared-state-store";
import { POST } from "../preview/route";
import { GET as GET_ASSET } from "../preview/[token]/[missionId]/[[...asset]]/route";
import {
  buildPreviewInspectorBridgeScript,
  isSensitiveFieldHint,
  PREVIEW_INSPECTOR_ASSET_NAME,
  sanitizePickedElement,
  sanitizeRecordedStep,
  validatePreviewTargetOrigin,
} from "./preview-inspector-bridge";
import {
  clearAllPreviewSessionsForTest,
  rewritePreviewHtml,
} from "./preview-sessions";

describe("preview-inspector-bridge security & asset virtual route", () => {
  const prevOutputRoot = process.env.MISSION_OUTPUT_ROOT;
  const prevBypass = process.env.OPERATOR_SESSION_BYPASS;
  let tempRoot = "";
  const missionId = "mission-insp-test-1";
  const validNonce = "a1b2c3d4e5f60718293a4b5c6d7e8f90";

  beforeEach(() => {
    clearAllPreviewSessionsForTest();
    tempRoot = mkdtempSync(path.join(os.tmpdir(), "tf-insp-"));
    const distDir = path.join(tempRoot, missionId, "dist");
    mkdirSync(distDir, { recursive: true });
    writeFileSync(
      path.join(distDir, "index.html"),
      '<!DOCTYPE html><html><head></head><body><button id="cta">Buy</button></body></html>',
      "utf8",
    );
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

  it("identifies sensitive hints and sanitizes picked elements & workflow steps", () => {
    expect(isSensitiveFieldHint("user_password")).toBe(true);
    expect(isSensitiveFieldHint("api-key-input")).toBe(true);
    expect(isSensitiveFieldHint("credit_card")).toBe(true);
    expect(isSensitiveFieldHint("search_query")).toBe(false);

    expect(sanitizePickedElement(null)).toBeNull();
    expect(sanitizePickedElement({ selector: "   " })).toBeNull();
    const picked = sanitizePickedElement({
      selector: "#cta",
      tag_name: "BUTTON",
      role: "button",
      accessible_label: "Buy Now",
      contrast_ratio: 7.426,
      bounding_rect: { x: 10.4, y: 20.6, width: 120, height: 40 },
      computed_styles: {
        color: "rgb(255, 255, 255)",
        fontSize: "16px",
        disallowedSecretStyle: "ignored",
      },
    });
    expect(picked).toEqual({
      selector: "#cta",
      tag_name: "button",
      role: "button",
      accessible_label: "Buy Now",
      contrast_ratio: 7.43,
      bounding_rect: { x: 10, y: 21, width: 120, height: 40 },
      computed_styles: { color: "rgb(255, 255, 255)", fontSize: "16px" },
    });

    expect(sanitizeRecordedStep(null)).toBeNull();
    expect(sanitizeRecordedStep({ action: "eval_evil" })).toBeNull();

    // Sensitive password / token inputs are scrubbed to [OMITTED_AT_CAPTURE]
    const pwStep = sanitizeRecordedStep({
      action: "fill",
      name: "account_password",
      value: "SuperSecret123!",
      target: { selector: "#pw", tag: "input", type: "password", name: "account_password" },
    });
    expect(pwStep?.sensitive_omitted).toBe(true);
    expect(pwStep?.value).toBe("[OMITTED_AT_CAPTURE]");

    const normalStep = sanitizeRecordedStep({
      action: "assert_text",
      expected_text: "Order Confirmed",
      target: { selector: "[data-testid=\"banner\"]", tag: "div", role: "status", testid: "banner" },
    });
    expect(normalStep?.sensitive_omitted).toBeUndefined();
    expect(normalStep?.expected_text).toBe("Order Confirmed");
  });

  it("validates 128-bit bridge nonce and exact targetOrigin, eliminating wildcard postMessage", () => {
    const validOrigin = "http://127.0.0.1:3100";
    expect(() => buildPreviewInspectorBridgeScript("not-hex", validOrigin)).toThrow(
      /Invalid preview inspector/,
    );

    // Reject wildcard, null, credentials, paths, queries, fragments, non-http(s), trailing slash, default port mismatch
    for (const badOrigin of [
      "",
      "*",
      "null",
      "http://127.0.0.1:3100/",
      "http://127.0.0.1:3100/path",
      "http://127.0.0.1:3100?a=1",
      "http://127.0.0.1:3100#frag",
      "http://user:pass@127.0.0.1:3100",
      "javascript:alert(1)",
      "file:///tmp/index.html",
      "ws://127.0.0.1:3100",
      "http://127.0.0.1:80",
      " http://127.0.0.1:3100",
    ]) {
      expect(() => validatePreviewTargetOrigin(badOrigin)).toThrow(
        /Invalid preview inspector target origin/,
      );
      expect(() => buildPreviewInspectorBridgeScript(validNonce, badOrigin)).toThrow(
        /Invalid preview inspector target origin/,
      );
    }

    // Accept exact loopback http and caller-provided https origins
    for (const goodOrigin of [
      "http://127.0.0.1:3100",
      "http://localhost:3100",
      "http://[::1]:3100",
      "https://mc.example.com",
    ]) {
      expect(validatePreviewTargetOrigin(goodOrigin)).toBe(goodOrigin);
    }

    const script = buildPreviewInspectorBridgeScript(validNonce, validOrigin);
    expect(script).toContain(validNonce);
    expect(script).toContain(`var TARGET_ORIGIN = "${validOrigin}"`);
    expect(script).toContain("}, TARGET_ORIGIN);");
    expect(script).not.toContain('}, "*");');
    expect(script).toContain("if (event.origin !== TARGET_ORIGIN) return;");
    expect(script).toContain("thefactory-preview-inspector");
    expect(script).toContain("attachShadow");

    // Default HTML rewrite NEVER injects __thefactory_inspector.js
    const baseHtml = rewritePreviewHtml("<html><head></head><body>Hi</body></html>", "/base");
    expect(baseHtml).not.toContain(PREVIEW_INSPECTOR_ASSET_NAME);

    // Invalid nonce does not inject script
    const badNonceHtml = rewritePreviewHtml("<html><head></head><body>Hi</body></html>", "/base", {
      inspectorEnabled: true,
      bridgeNonce: "short",
    });
    expect(badNonceHtml).not.toContain(PREVIEW_INSPECTOR_ASSET_NAME);

    // Valid opt-in inspector injects virtual script tag
    const optInHtml = rewritePreviewHtml("<html><head></head><body>Hi</body></html>", "/base", {
      inspectorEnabled: true,
      bridgeNonce: validNonce,
    });
    expect(optInHtml).toContain(`/base/${PREVIEW_INSPECTOR_ASSET_NAME}?nonce=${validNonce}`);
  });

  it("executes bridge script enforcing exact targetOrigin on incoming and outgoing postMessage", () => {
    const allowedOrigin = "http://127.0.0.1:3100";
    const script = buildPreviewInspectorBridgeScript(validNonce, allowedOrigin);
    const parentPostMessage = vi.fn();
    const listeners = new Map<string, Array<(event: unknown) => void>>();
    const docListeners = new Map<string, Array<(event: unknown) => void>>();
    const fakeParent = { postMessage: parentPostMessage };
    const fakeWindow = {
      parent: fakeParent,
      addEventListener(type: string, fn: (event: unknown) => void) {
        const list = listeners.get(type) ?? [];
        list.push(fn);
        listeners.set(type, list);
      },
    };
    const fakeDocument = {
      body: null,
      addEventListener(type: string, fn: (event: unknown) => void) {
        const list = docListeners.get(type) ?? [];
        list.push(fn);
        docListeners.set(type, list);
      },
    };

    const run = new Function("window", "document", script);
    run(fakeWindow, fakeDocument);

    // Initial bridge_ready uses exact allowedOrigin (never "*")
    expect(parentPostMessage).toHaveBeenCalledTimes(1);
    expect(parentPostMessage).toHaveBeenLastCalledWith(
      expect.objectContaining({
        source: "thefactory-preview-inspector",
        bridgeNonce: validNonce,
        kind: "bridge_ready",
      }),
      allowedOrigin,
    );

    const onMessage = listeners.get("message")?.[0];
    expect(onMessage).toBeDefined();

    // Reject wrong origin even when source and nonce match
    parentPostMessage.mockClear();
    onMessage!({
      source: fakeParent,
      origin: "https://evil.example",
      data: { source: "thefactory-host", bridgeNonce: validNonce, mode: "pick" },
    });
    expect(parentPostMessage).not.toHaveBeenCalled();

    // Accept exact targetOrigin + source + nonce, and ack to exact targetOrigin
    onMessage!({
      source: fakeParent,
      origin: allowedOrigin,
      data: { source: "thefactory-host", bridgeNonce: validNonce, mode: "pick" },
    });
    expect(parentPostMessage).toHaveBeenCalledTimes(1);
    expect(parentPostMessage).toHaveBeenLastCalledWith(
      expect.objectContaining({
        source: "thefactory-preview-inspector",
        bridgeNonce: validNonce,
        kind: "mode_ack",
        payload: { mode: "pick" },
      }),
      allowedOrigin,
    );
  });

  it("serves virtual __thefactory_inspector.js with exact request origin and rejects spoofed Host headers", async () => {
    const startRes = await POST(
      new NextRequest("http://127.0.0.1:3100/api/local/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ missionId }),
      }),
    );
    expect(startRes.status).toBe(200);
    const session = (await startRes.json()) as { entryUrl: string; kind: string };
    expect(session.kind).toBe("static");
    const token = session.entryUrl.split("/")[4]!;

    // Bad nonce rejected with 400
    const badJsRes = await GET_ASSET(
      new NextRequest(
        `http://127.0.0.1:3100/api/local/preview/${token}/${missionId}/${PREVIEW_INSPECTOR_ASSET_NAME}?nonce=bad`,
      ),
      { params: Promise.resolve({ token, missionId, asset: [PREVIEW_INSPECTOR_ASSET_NAME] }) },
    );
    expect(badJsRes.status).toBe(400);

    // Spoofed/untrusted Host header rejected with 403
    const spoofHostRes = await GET_ASSET(
      new NextRequest(
        `http://127.0.0.1:3100/api/local/preview/${token}/${missionId}/${PREVIEW_INSPECTOR_ASSET_NAME}?nonce=${validNonce}`,
        { headers: { host: "evil.example:3100" } },
      ),
      { params: Promise.resolve({ token, missionId, asset: [PREVIEW_INSPECTOR_ASSET_NAME] }) },
    );
    expect(spoofHostRes.status).toBe(403);

    // Spoofed loopback port rejected with 403
    const spoofPortRes = await GET_ASSET(
      new NextRequest(
        `http://127.0.0.1:3100/api/local/preview/${token}/${missionId}/${PREVIEW_INSPECTOR_ASSET_NAME}?nonce=${validNonce}`,
        { headers: { host: "127.0.0.1:9999" } },
      ),
      { params: Promise.resolve({ token, missionId, asset: [PREVIEW_INSPECTOR_ASSET_NAME] }) },
    );
    expect(spoofPortRes.status).toBe(403);

    // Untrusted request URL host rejected with 403
    const untrustedOriginRes = await GET_ASSET(
      new NextRequest(
        `https://attacker.example/api/local/preview/${token}/${missionId}/${PREVIEW_INSPECTOR_ASSET_NAME}?nonce=${validNonce}`,
      ),
      { params: Promise.resolve({ token, missionId, asset: [PREVIEW_INSPECTOR_ASSET_NAME] }) },
    );
    expect(untrustedOriginRes.status).toBe(403);

    // Valid nonce returns JS with PREVIEW_CSP (no allow-same-origin) and exact TARGET_ORIGIN
    // (preserving 127.0.0.1 when Host header matches loopback alias of NextRequest's normalized localhost)
    const jsRes = await GET_ASSET(
      new NextRequest(
        `http://127.0.0.1:3100/api/local/preview/${token}/${missionId}/${PREVIEW_INSPECTOR_ASSET_NAME}?nonce=${validNonce}`,
        { headers: { host: "127.0.0.1:3100" } },
      ),
      { params: Promise.resolve({ token, missionId, asset: [PREVIEW_INSPECTOR_ASSET_NAME] }) },
    );
    expect(jsRes.status).toBe(200);
    expect(jsRes.headers.get("content-type")).toContain("application/javascript");
    const csp = jsRes.headers.get("content-security-policy") ?? "";
    expect(csp).toContain("sandbox allow-scripts allow-forms allow-pointer-lock allow-modals;");
    expect(csp).not.toContain("allow-same-origin");
    const jsBody = await jsRes.text();
    expect(jsBody).toContain(validNonce);
    expect(jsBody).toContain('var TARGET_ORIGIN = "http://127.0.0.1:3100"');
    expect(jsBody).not.toContain('}, "*");');

    // Opt-in HTML request with __tf_inspector=1&__tf_nonce=... embeds virtual script tag
    const htmlRes = await GET_ASSET(
      new NextRequest(
        `http://127.0.0.1:3100${session.entryUrl}?__tf_inspector=1&__tf_nonce=${validNonce}`,
        { headers: { "sec-fetch-dest": "iframe" } },
      ),
      { params: Promise.resolve({ token, missionId, asset: ["index.html"] }) },
    );
    expect(htmlRes.status).toBe(200);
    const htmlBody = await htmlRes.text();
    expect(htmlBody).toContain(`${PREVIEW_INSPECTOR_ASSET_NAME}?nonce=${validNonce}`);
  });
});
