import { act, createElement, type RefObject } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { usePreviewInspectorBridge } from "./usePreviewInspectorBridge";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function dispatchMessage(opts: {
  source: MessageEventSource | null;
  origin: string;
  data: unknown;
}) {
  window.dispatchEvent(
    new MessageEvent("message", {
      source: opts.source,
      origin: opts.origin,
      data: opts.data,
    }),
  );
}

describe("usePreviewInspectorBridge", () => {
  let container: HTMLDivElement;
  let root: Root;
  let postMessageMock: ReturnType<typeof vi.fn>;
  let fakeContentWindow: Window;
  let iframeRef: RefObject<HTMLIFrameElement | null>;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    postMessageMock = vi.fn();
    fakeContentWindow = { postMessage: postMessageMock } as unknown as Window;
    iframeRef = {
      current: { contentWindow: fakeContentWindow } as unknown as HTMLIFrameElement,
    };
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
  });

  it("activates bridge with a 128-bit hex nonce and strictly validates event.source, origin, source tag, and nonce", async () => {
    let latest!: ReturnType<typeof usePreviewInspectorBridge>;
    function Harness({ sessionId }: { sessionId: string }) {
      latest = usePreviewInspectorBridge({
        iframeRef,
        entryUrl: "/api/local/preview/tok/m1/index.html",
        sessionId,
      });
      return null;
    }

    await act(async () => {
      root.render(createElement(Harness, { sessionId: "sess-1" }));
    });

    expect(latest.bridgeActivated).toBe(false);
    expect(latest.bridgeNonce).toMatch(/^[a-f0-9]{32}$/);
    expect(latest.effectiveEntryUrl).toBe("/api/local/preview/tok/m1/index.html");

    await act(async () => {
      latest.selectMode("pick");
    });

    expect(latest.bridgeActivated).toBe(true);
    expect(latest.mode).toBe("pick");
    expect(latest.effectiveEntryUrl).toContain(
      `__tf_inspector=1&__tf_nonce=${latest.bridgeNonce}`,
    );
    expect(postMessageMock).toHaveBeenCalledWith(
      {
        source: "thefactory-host",
        bridgeNonce: latest.bridgeNonce,
        mode: "pick",
      },
      "*",
    );

    const validPickedPayload = {
      selector: "#save-btn",
      tag_name: "button",
      role: "button",
      accessible_label: "Save",
      contrast_ratio: 6.5,
      bounding_rect: { x: 0, y: 0, width: 80, height: 32 },
      computed_styles: { color: "rgb(0, 0, 0)" },
    };

    // Rejected: wrong event.source
    await act(async () => {
      dispatchMessage({
        source: window,
        origin: "null",
        data: {
          source: "thefactory-preview-inspector",
          bridgeNonce: latest.bridgeNonce,
          kind: "element_picked",
          payload: validPickedPayload,
        },
      });
    });
    expect(latest.pickedElement).toBeNull();

    // Rejected: non-opaque origin (must be "null" or "")
    await act(async () => {
      dispatchMessage({
        source: fakeContentWindow,
        origin: "https://evil.example",
        data: {
          source: "thefactory-preview-inspector",
          bridgeNonce: latest.bridgeNonce,
          kind: "element_picked",
          payload: validPickedPayload,
        },
      });
    });
    expect(latest.pickedElement).toBeNull();

    // Rejected: wrong message source tag
    await act(async () => {
      dispatchMessage({
        source: fakeContentWindow,
        origin: "null",
        data: {
          source: "untrusted-source",
          bridgeNonce: latest.bridgeNonce,
          kind: "element_picked",
          payload: validPickedPayload,
        },
      });
    });
    expect(latest.pickedElement).toBeNull();

    // Rejected: wrong nonce
    await act(async () => {
      dispatchMessage({
        source: fakeContentWindow,
        origin: "null",
        data: {
          source: "thefactory-preview-inspector",
          bridgeNonce: "00000000000000000000000000000000",
          kind: "element_picked",
          payload: validPickedPayload,
        },
      });
    });
    expect(latest.pickedElement).toBeNull();

    // bridge_ready resyncs current mode
    postMessageMock.mockClear();
    await act(async () => {
      dispatchMessage({
        source: fakeContentWindow,
        origin: "null",
        data: {
          source: "thefactory-preview-inspector",
          bridgeNonce: latest.bridgeNonce,
          kind: "bridge_ready",
        },
      });
    });
    expect(postMessageMock).toHaveBeenCalledWith(
      expect.objectContaining({ mode: "pick", bridgeNonce: latest.bridgeNonce }),
      "*",
    );

    // Accepted: valid opaque origin, source, tag, and nonce
    await act(async () => {
      dispatchMessage({
        source: fakeContentWindow,
        origin: "null",
        data: {
          source: "thefactory-preview-inspector",
          bridgeNonce: latest.bridgeNonce,
          kind: "element_picked",
          payload: validPickedPayload,
        },
      });
    });
    expect(latest.pickedElement?.selector).toBe("#save-btn");
    expect(latest.mode).toBe("off");

    // Record workflow steps, auto-transition assert -> record, and enforce 64-step cap
    await act(async () => {
      latest.selectMode("assert");
    });
    await act(async () => {
      dispatchMessage({
        source: fakeContentWindow,
        origin: "",
        data: {
          source: "thefactory-preview-inspector",
          bridgeNonce: latest.bridgeNonce,
          kind: "workflow_step",
          payload: {
            action: "assert_text",
            expected_text: "Saved",
            target: { selector: ".toast", tag: "div" },
          },
        },
      });
    });
    expect(latest.mode).toBe("record");
    expect(latest.recordedSteps).toHaveLength(1);

    await act(async () => {
      for (let i = 0; i < 70; i++) {
        dispatchMessage({
          source: fakeContentWindow,
          origin: "null",
          data: {
            source: "thefactory-preview-inspector",
            bridgeNonce: latest.bridgeNonce,
            kind: "workflow_step",
            payload: {
              action: "click",
              target: { selector: `#btn-${i}`, tag: "button" },
            },
          },
        });
      }
    });
    expect(latest.recordedSteps).toHaveLength(64);

    // Session reset rotates nonce and clears state
    const oldNonce = latest.bridgeNonce;
    await act(async () => {
      root.render(createElement(Harness, { sessionId: "sess-2" }));
    });
    expect(latest.bridgeNonce).not.toBe(oldNonce);
    expect(latest.bridgeActivated).toBe(false);
    expect(latest.recordedSteps).toHaveLength(0);
    expect(latest.pickedElement).toBeNull();
  });
});
