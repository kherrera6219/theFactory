import { sanitizeUserText } from "../../../lib/security";

export const PREVIEW_INSPECTOR_ASSET_NAME = "__thefactory_inspector.js";
export const BRIDGE_NONCE_RE = /^[a-f0-9]{32}$/;

export const SENSITIVE_FIELD_TOKENS = [
  "password",
  "passcode",
  "token",
  "secret",
  "api_key",
  "apikey",
  "ssn",
  "credit_card",
  "card_number",
  "cvv",
  "authorization",
  "cookie",
] as const;

export const ALLOWED_COMPUTED_STYLE_KEYS = [
  "color",
  "backgroundColor",
  "fontSize",
  "fontWeight",
  "padding",
  "margin",
  "display",
  "borderRadius",
] as const;

export type PickedElementPayload = {
  selector: string;
  tag_name: string;
  role: string | null;
  accessible_label: string | null;
  contrast_ratio: number | null;
  bounding_rect: { x: number; y: number; width: number; height: number };
  computed_styles: Record<string, string>;
};

export type RecordedWorkflowStep = {
  action: "click" | "fill" | "select" | "press_key" | "assert_text" | "assert_visible";
  field?: string;
  name?: string;
  label?: string;
  value?: string;
  expected_text?: string;
  sensitive_omitted?: boolean;
  target: {
    role?: string;
    label?: string;
    selector: string;
    testid?: string;
    tag: string;
    name?: string;
    type?: string;
  };
};

export function isSensitiveFieldHint(rawHint: string): boolean {
  const lowered = String(rawHint || "").trim().toLowerCase().replace(/-/g, "_");
  return SENSITIVE_FIELD_TOKENS.some((tok) => lowered.includes(tok));
}

export function sanitizePickedElement(raw: unknown): PickedElementPayload | null {
  if (!raw || typeof raw !== "object") return null;
  const obj = raw as Record<string, unknown>;
  const selector = sanitizeUserText(String(obj.selector ?? "")).slice(0, 256).trim();
  if (!selector) return null;
  const tagName = sanitizeUserText(String(obj.tag_name ?? "div"))
    .toLowerCase()
    .replace(/[^a-z0-9-]/g, "")
    .slice(0, 32) || "div";
  const role =
    typeof obj.role === "string" && obj.role.trim()
      ? sanitizeUserText(obj.role).slice(0, 64)
      : null;
  const accessibleLabel =
    typeof obj.accessible_label === "string" && obj.accessible_label.trim()
      ? sanitizeUserText(obj.accessible_label).slice(0, 140)
      : null;
  const contrast =
    typeof obj.contrast_ratio === "number" && Number.isFinite(obj.contrast_ratio)
      ? Math.round(obj.contrast_ratio * 100) / 100
      : null;
  const rawRect = (obj.bounding_rect && typeof obj.bounding_rect === "object"
    ? obj.bounding_rect
    : {}) as Record<string, unknown>;
  const num = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? Math.round(v) : 0);

  const rawStyles =
    obj.computed_styles && typeof obj.computed_styles === "object"
      ? (obj.computed_styles as Record<string, unknown>)
      : {};
  const computedStyles: Record<string, string> = {};
  for (const key of ALLOWED_COMPUTED_STYLE_KEYS) {
    if (typeof rawStyles[key] === "string" && rawStyles[key].trim()) {
      computedStyles[key] = sanitizeUserText(String(rawStyles[key])).slice(0, 80);
    }
  }

  return {
    selector,
    tag_name: tagName,
    role,
    accessible_label: accessibleLabel,
    contrast_ratio: contrast,
    bounding_rect: {
      x: num(rawRect.x),
      y: num(rawRect.y),
      width: num(rawRect.width),
      height: num(rawRect.height),
    },
    computed_styles: computedStyles,
  };
}

export function sanitizeRecordedStep(raw: unknown): RecordedWorkflowStep | null {
  if (!raw || typeof raw !== "object") return null;
  const obj = raw as Record<string, unknown>;
  const rawAction = String(obj.action ?? "click").toLowerCase();
  const allowedActions = new Set([
    "click",
    "fill",
    "select",
    "press_key",
    "assert_text",
    "assert_visible",
  ]);
  if (!allowedActions.has(rawAction)) return null;
  const targetRaw =
    obj.target && typeof obj.target === "object"
      ? (obj.target as Record<string, unknown>)
      : {};
  const selector = sanitizeUserText(String(targetRaw.selector ?? "body")).slice(0, 240) || "body";
  const tag =
    sanitizeUserText(String(targetRaw.tag ?? "div"))
      .toLowerCase()
      .replace(/[^a-z0-9-]/g, "")
      .slice(0, 32) || "div";
  const role = typeof targetRaw.role === "string" ? sanitizeUserText(targetRaw.role).slice(0, 48) : undefined;
  const label = typeof targetRaw.label === "string" ? sanitizeUserText(targetRaw.label).slice(0, 120) : undefined;
  const name = typeof targetRaw.name === "string" ? sanitizeUserText(targetRaw.name).slice(0, 80) : undefined;
  const inputType = typeof targetRaw.type === "string" ? sanitizeUserText(targetRaw.type).slice(0, 32) : undefined;
  const testid = typeof targetRaw.testid === "string" ? sanitizeUserText(targetRaw.testid).slice(0, 80) : undefined;

  const hint = [obj.field, obj.name, obj.label, name, label, inputType].filter(Boolean).join(" ");
  const sensitive =
    Boolean(obj.sensitive_omitted) ||
    inputType === "password" ||
    isSensitiveFieldHint(hint);

  let value: string | undefined;
  if (obj.value !== undefined) {
    value = sensitive
      ? "[OMITTED_AT_CAPTURE]"
      : sanitizeUserText(String(obj.value)).slice(0, 240);
  }
  const expectedText =
    typeof obj.expected_text === "string"
      ? sanitizeUserText(obj.expected_text).slice(0, 240)
      : undefined;

  return {
    action: rawAction as RecordedWorkflowStep["action"],
    ...(name ? { name } : {}),
    ...(label ? { label } : {}),
    ...(value !== undefined ? { value } : {}),
    ...(expectedText ? { expected_text: expectedText } : {}),
    ...(sensitive ? { sensitive_omitted: true } : {}),
    target: {
      selector,
      tag,
      ...(role ? { role } : {}),
      ...(label ? { label } : {}),
      ...(testid ? { testid } : {}),
      ...(name ? { name } : {}),
      ...(inputType ? { type: inputType } : {}),
    },
  };
}

export function validatePreviewTargetOrigin(targetOrigin: string): string {
  if (typeof targetOrigin !== "string") {
    throw new Error("Invalid preview inspector target origin.");
  }
  const value = targetOrigin.trim();
  if (!value || value !== targetOrigin || value === "*" || value === "null") {
    throw new Error("Invalid preview inspector target origin.");
  }
  let parsed: URL;
  try {
    parsed = new URL(value);
  } catch {
    throw new Error("Invalid preview inspector target origin.");
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new Error("Invalid preview inspector target origin.");
  }
  if (parsed.username || parsed.password) {
    throw new Error("Invalid preview inspector target origin.");
  }
  if (parsed.pathname !== "/" || parsed.search !== "" || parsed.hash !== "") {
    throw new Error("Invalid preview inspector target origin.");
  }
  if (parsed.origin === "null" || parsed.origin !== value) {
    throw new Error("Invalid preview inspector target origin.");
  }
  return parsed.origin;
}

export function buildPreviewInspectorBridgeScript(
  bridgeNonce: string,
  targetOrigin: string,
): string {
  if (!BRIDGE_NONCE_RE.test(bridgeNonce)) {
    throw new Error("Invalid preview inspector bridge nonce.");
  }
  const safeTargetOrigin = validatePreviewTargetOrigin(targetOrigin);
  const safeNonceJson = JSON.stringify(bridgeNonce);
  const safeTargetOriginJson = JSON.stringify(safeTargetOrigin);
  const sensitiveTokensJson = JSON.stringify(SENSITIVE_FIELD_TOKENS);
  const styleKeysJson = JSON.stringify(ALLOWED_COMPUTED_STYLE_KEYS);

  return `(function(){
  "use strict";
  var NONCE = ${safeNonceJson};
  var TARGET_ORIGIN = ${safeTargetOriginJson};
  var SENSITIVE = ${sensitiveTokensJson};
  var STYLE_KEYS = ${styleKeysJson};
  var mode = "off";
  var overlayHost = null;
  var overlayBox = null;

  function send(kind, payload) {
    try {
      window.parent.postMessage({
        source: "thefactory-preview-inspector",
        bridgeNonce: NONCE,
        kind: kind,
        payload: payload,
        timestamp: Date.now()
      }, TARGET_ORIGIN);
    } catch (_) {}
  }

  function ensureOverlay() {
    if (overlayBox || !document.body) return;
    overlayHost = document.createElement("div");
    overlayHost.setAttribute("data-thefactory-inspector", "true");
    overlayHost.style.cssText = "position:fixed;inset:0;pointer-events:none;z-index:2147483646;";
    var root = overlayHost.attachShadow ? overlayHost.attachShadow({ mode: "closed" }) : overlayHost;
    overlayBox = document.createElement("div");
    overlayBox.style.cssText = "position:fixed;display:none;border:2px solid Highlight;pointer-events:none;box-sizing:border-box;";
    root.appendChild(overlayBox);
    document.body.appendChild(overlayHost);
  }

  function hideOverlay() {
    if (overlayBox) overlayBox.style.display = "none";
  }

  function isSensitiveEl(el) {
    if (!el) return false;
    var type = String(el.type || "").toLowerCase();
    var auto = String(el.autocomplete || "").toLowerCase();
    if (type === "password" || auto.indexOf("cc-") === 0 || auto.indexOf("password") >= 0) return true;
    var bag = [el.name, el.id, el.placeholder, el.getAttribute && el.getAttribute("aria-label")].join(" ").toLowerCase().replace(/-/g, "_");
    for (var i = 0; i < SENSITIVE.length; i++) {
      if (bag.indexOf(SENSITIVE[i]) >= 0) return true;
    }
    return false;
  }

  function buildSelector(el) {
    if (!el || !el.tagName) return "body";
    var tid = el.getAttribute && el.getAttribute("data-testid");
    if (tid) return '[data-testid="' + String(tid).replace(/"/g, "") + '"]';
    if (el.id && el.id.indexOf(":") < 0) return "#" + el.id;
    var parts = [];
    var cur = el;
    var depth = 0;
    while (cur && cur.nodeType === 1 && depth < 4 && cur.tagName.toLowerCase() !== "html") {
      var tag = cur.tagName.toLowerCase();
      var parent = cur.parentElement;
      if (parent) {
        var siblings = Array.prototype.filter.call(parent.children, function(c){ return c.tagName === cur.tagName; });
        if (siblings.length > 1) {
          tag += ":nth-of-type(" + (siblings.indexOf(cur) + 1) + ")";
        }
      }
      parts.unshift(tag);
      cur = parent;
      depth += 1;
    }
    return parts.join(" > ") || "body";
  }

  function accessibleLabel(el) {
    if (!el) return "";
    var aria = el.getAttribute && el.getAttribute("aria-label");
    if (aria) return String(aria).trim().slice(0, 120);
    if (el.id) {
      var lbl = document.querySelector('label[for="' + el.id.replace(/"/g, "") + '"]');
      if (lbl && lbl.textContent) return lbl.textContent.trim().slice(0, 120);
    }
    var txt = (el.innerText || el.getAttribute && el.getAttribute("placeholder") || "").trim().replace(/\\s+/g, " ");
    return isSensitiveEl(el) ? "" : txt.slice(0, 120);
  }

  function inferRole(el) {
    var explicit = el.getAttribute && el.getAttribute("role");
    if (explicit) return explicit;
    var tag = el.tagName.toLowerCase();
    if (tag === "button") return "button";
    if (tag === "a" && el.getAttribute("href")) return "link";
    if (tag === "input" || tag === "textarea") return "textbox";
    if (tag === "select") return "combobox";
    return null;
  }

  function computeContrast(el) {
    try {
      function parseRgb(s) {
        var m = String(s || "").match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([0-9.]+))?\\)/i);
        return m ? { r: +m[1], g: +m[2], b: +m[3], a: m[4] === undefined ? 1 : +m[4] } : null;
      }
      function lum(c) {
        var ch = [c.r, c.g, c.b].map(function(v){ var s = v / 255; return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4); });
        return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
      }
      var fg = parseRgb(window.getComputedStyle(el).color);
      var cur = el, bg = null;
      while (cur && cur.nodeType === 1) {
        var c = parseRgb(window.getComputedStyle(cur).backgroundColor);
        if (c && c.a > 0.1) { bg = c; break; }
        cur = cur.parentElement;
      }
      if (!fg) return null;
      bg = bg || { r: 255, g: 255, b: 255, a: 1 };
      var l1 = lum(fg), l2 = lum(bg);
      return Math.round(((Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05)) * 100) / 100;
    } catch (_) { return null; }
  }

  document.addEventListener("mousemove", function(e) {
    if (mode !== "pick" && mode !== "assert") return;
    var t = e.target;
    if (!t || !t.getBoundingClientRect || (overlayHost && overlayHost.contains(t))) return;
    ensureOverlay();
    var r = t.getBoundingClientRect();
    if (overlayBox) {
      overlayBox.style.display = "block";
      overlayBox.style.left = r.left + "px";
      overlayBox.style.top = r.top + "px";
      overlayBox.style.width = r.width + "px";
      overlayBox.style.height = r.height + "px";
    }
  }, true);

  document.addEventListener("click", function(e) {
    if (mode === "off") return;
    var t = e.target;
    if (!t || !t.tagName || (overlayHost && overlayHost.contains(t))) return;
    if (mode === "pick") {
      e.preventDefault();
      e.stopPropagation();
      hideOverlay();
      var cs = window.getComputedStyle(t);
      var styles = {};
      for (var i = 0; i < STYLE_KEYS.length; i++) {
        var k = STYLE_KEYS[i];
        if (cs[k]) styles[k] = String(cs[k]).slice(0, 80);
      }
      var rect = t.getBoundingClientRect();
      send("element_picked", {
        selector: buildSelector(t),
        tag_name: t.tagName.toLowerCase(),
        role: inferRole(t),
        accessible_label: accessibleLabel(t),
        contrast_ratio: computeContrast(t),
        bounding_rect: { x: rect.left, y: rect.top, width: rect.width, height: rect.height },
        computed_styles: styles
      });
      return;
    }
    if (mode === "assert") {
      e.preventDefault();
      e.stopPropagation();
      hideOverlay();
      var txt = accessibleLabel(t) || String(t.innerText || "").trim().slice(0, 120);
      send("workflow_step", {
        action: txt ? "assert_text" : "assert_visible",
        expected_text: txt,
        target: {
          selector: buildSelector(t),
          tag: t.tagName.toLowerCase(),
          role: inferRole(t),
          label: accessibleLabel(t),
          testid: t.getAttribute("data-testid") || undefined
        }
      });
      return;
    }
    if (mode === "record") {
      var tag = t.tagName.toLowerCase();
      if (tag === "input" || tag === "textarea" || tag === "select") return;
      send("workflow_step", {
        action: "click",
        target: {
          selector: buildSelector(t),
          tag: tag,
          role: inferRole(t),
          label: accessibleLabel(t),
          testid: t.getAttribute("data-testid") || undefined
        }
      });
    }
  }, true);

  document.addEventListener("change", function(e) {
    if (mode !== "record") return;
    var t = e.target;
    if (!t || !t.tagName) return;
    var tag = t.tagName.toLowerCase();
    var sens = isSensitiveEl(t);
    send("workflow_step", {
      action: tag === "select" ? "select" : "fill",
      name: t.name || undefined,
      label: accessibleLabel(t) || undefined,
      value: sens ? "[OMITTED_AT_CAPTURE]" : String(t.value || "").slice(0, 200),
      sensitive_omitted: sens,
      target: {
        selector: buildSelector(t),
        tag: tag,
        role: inferRole(t),
        label: accessibleLabel(t) || undefined,
        name: t.name || undefined,
        type: t.type || undefined,
        testid: t.getAttribute("data-testid") || undefined
      }
    });
  }, true);

  window.addEventListener("message", function(event) {
    if (event.source !== window.parent) return;
    if (event.origin !== TARGET_ORIGIN) return;
    var d = event.data;
    if (!d || d.source !== "thefactory-host" || d.bridgeNonce !== NONCE) return;
    if (d.mode === "off" || d.mode === "pick" || d.mode === "record" || d.mode === "assert") {
      mode = d.mode;
      if (mode !== "pick" && mode !== "assert") hideOverlay();
      send("mode_ack", { mode: mode });
    }
  });

  send("bridge_ready", { mode: mode });
})();\n`;
}
