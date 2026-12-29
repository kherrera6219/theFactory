// @vitest-environment node
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";

import { NextRequest } from "next/server";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { clearLocalSharedStateForTest } from "../../../lib/server/shared-state-store";
import { POST } from "../preview/route";
import { GET as GET_ASSET } from "../preview/[token]/[missionId]/[[...asset]]/route";
import {
  buildPreviewInspectorBridgeScript,
  isSensitiveFieldHint,
  PREVIEW_INSPECTOR_ASSET_NAME,
  sanitizePickedElement,
  sanitizeRecordedStep,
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

  it("validates 128-bit bridge nonce and injects virtual script only when inspectorEnabled", () => {
    expect(() => buildPreviewInspectorBridgeScript("not-hex")).toThrow(/Invalid preview inspector/);
    const script = buildPreviewInspectorBridgeScript(validNonce);
    expect(script).toContain(validNonce);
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

  it("serves virtual __thefactory_inspector.js and rewritten HTML under strict sandbox CSP without allow-same-origin", async () => {
    const startRes = await POST(
      new NextRequest("http://127.0.0.1:3100/api/local/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ missionId }),
      }),
    );
    expect(startRes.status).toBe(200);
    const session = (await startRes.json()) as { entryUrl: string };
    const token = session.entryUrl.split("/")[4]!;

    // Bad nonce rejected with 400
    const badJsRes = await GET_ASSET(
      new NextRequest(
        `http://127.0.0.1:3100/api/local/preview/${token}/${missionId}/${PREVIEW_INSPECTOR_ASSET_NAME}?nonce=bad`,
      ),
      { params: Promise.resolve({ token, missionId, asset: [PREVIEW_INSPECTOR_ASSET_NAME] }) },
    );
    expect(badJsRes.status).toBe(400);

    // Valid nonce returns JS with PREVIEW_CSP (no allow-same-origin)
    const jsRes = await GET_ASSET(
      new NextRequest(
        `http://127.0.0.1:3100/api/local/preview/${token}/${missionId}/${PREVIEW_INSPECTOR_ASSET_NAME}?nonce=${validNonce}`,
      ),
      { params: Promise.resolve({ token, missionId, asset: [PREVIEW_INSPECTOR_ASSET_NAME] }) },
    );
    expect(jsRes.status).toBe(200);
    expect(jsRes.headers.get("content-type")).toContain("application/javascript");
    const csp = jsRes.headers.get("content-security-policy") ?? "";
    expect(csp).toContain("sandbox allow-scripts allow-forms allow-pointer-lock allow-modals;");
    expect(csp).not.toContain("allow-same-origin");
    expect(await jsRes.text()).toContain(validNonce);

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
