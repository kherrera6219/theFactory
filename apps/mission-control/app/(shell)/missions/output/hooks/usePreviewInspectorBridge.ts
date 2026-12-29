"use client";

import { useCallback, useEffect, useMemo, useState, type RefObject } from "react";
import {
  sanitizePickedElement,
  sanitizeRecordedStep,
  type PickedElementPayload,
  type RecordedWorkflowStep,
} from "../../../../api/local/_lib/preview-inspector-bridge";

export type PreviewInspectorMode = "off" | "pick" | "record" | "assert";

function generateHexNonce128(): string {
  const bytes = new Uint8Array(16);
  if (typeof globalThis.crypto?.getRandomValues === "function") {
    globalThis.crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < bytes.length; i++) {
      bytes[i] = Math.floor(Math.random() * 256);
    }
  }
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

export function usePreviewInspectorBridge(params: {
  iframeRef: RefObject<HTMLIFrameElement | null>;
  entryUrl: string | null;
  sessionId: string;
}) {
  const { iframeRef, entryUrl, sessionId } = params;
  const [mode, setMode] = useState<PreviewInspectorMode>("off");
  const [bridgeActivated, setBridgeActivated] = useState(false);
  const [bridgeNonce, setBridgeNonce] = useState<string>(() => generateHexNonce128());
  const [pickedElement, setPickedElement] = useState<PickedElementPayload | null>(null);
  const [recordedSteps, setRecordedSteps] = useState<RecordedWorkflowStep[]>([]);

  useEffect(() => {
    setMode("off");
    setBridgeActivated(false);
    setBridgeNonce(generateHexNonce128());
    setPickedElement(null);
    setRecordedSteps([]);
  }, [sessionId]);

  const sendModeToIframe = useCallback(
    (nextMode: PreviewInspectorMode, nonce: string) => {
      const targetWin = iframeRef.current?.contentWindow;
      if (!targetWin) return;
      try {
        targetWin.postMessage(
          {
            source: "thefactory-host",
            bridgeNonce: nonce,
            mode: nextMode,
          },
          "*",
        );
      } catch {
        // Sandboxed iframe may still be initializing; bridge_ready will resync.
      }
    },
    [iframeRef],
  );

  const selectMode = useCallback(
    (nextMode: PreviewInspectorMode) => {
      if (nextMode !== "off" && !bridgeActivated) {
        setBridgeActivated(true);
      }
      setMode(nextMode);
      sendModeToIframe(nextMode, bridgeNonce);
    },
    [bridgeActivated, bridgeNonce, sendModeToIframe],
  );

  const exitInspector = useCallback(() => {
    setMode("off");
    setBridgeActivated(false);
    setPickedElement(null);
  }, []);

  useEffect(() => {
    if (!bridgeActivated) return;

    function onMessage(event: MessageEvent) {
      const iframeWin = iframeRef.current?.contentWindow;
      if (!iframeWin || event.source !== iframeWin) {
        return;
      }
      // Sandboxed iframe without allow-same-origin MUST have opaque "null" origin ("" in jsdom).
      if (event.origin !== "null" && event.origin !== "") {
        return;
      }
      const data = event.data as {
        source?: unknown;
        bridgeNonce?: unknown;
        kind?: unknown;
        payload?: unknown;
      } | null;
      if (
        !data ||
        data.source !== "thefactory-preview-inspector" ||
        data.bridgeNonce !== bridgeNonce
      ) {
        return;
      }

      if (data.kind === "bridge_ready") {
        sendModeToIframe(mode, bridgeNonce);
        return;
      }
      if (data.kind === "element_picked") {
        const clean = sanitizePickedElement(data.payload);
        if (clean) {
          setPickedElement(clean);
          setMode("off");
          sendModeToIframe("off", bridgeNonce);
        }
        return;
      }
      if (data.kind === "workflow_step") {
        const step = sanitizeRecordedStep(data.payload);
        if (step) {
          setRecordedSteps((prev) => (prev.length >= 64 ? prev : [...prev, step]));
          if (step.action === "assert_text" || step.action === "assert_visible") {
            setMode("record");
            sendModeToIframe("record", bridgeNonce);
          }
        }
      }
    }

    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [bridgeActivated, bridgeNonce, iframeRef, mode, sendModeToIframe]);

  const effectiveEntryUrl = useMemo(() => {
    if (!entryUrl) return null;
    if (!bridgeActivated) return entryUrl;
    const sep = entryUrl.includes("?") ? "&" : "?";
    return `${entryUrl}${sep}__tf_inspector=1&__tf_nonce=${bridgeNonce}`;
  }, [bridgeActivated, bridgeNonce, entryUrl]);

  const clearRecordedSteps = useCallback(() => setRecordedSteps([]), []);
  const clearPickedElement = useCallback(() => setPickedElement(null), []);

  return {
    mode,
    bridgeActivated,
    bridgeNonce,
    effectiveEntryUrl,
    pickedElement,
    recordedSteps,
    selectMode,
    exitInspector,
    clearPickedElement,
    clearRecordedSteps,
  };
}
