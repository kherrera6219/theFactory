import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { GuidedTour } from "./guided-tour";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const TOUR_KEY = "hgr-tour-seen-v1";

describe("GuidedTour focus handling", () => {
  let container: HTMLDivElement;
  let root: Root;

  const card = () => document.querySelector<HTMLElement>(".tour-card");
  const advance = (ms: number) => act(async () => vi.advanceTimersByTime(ms));
  const press = (key: string, target: EventTarget = document.activeElement ?? document.body) =>
    act(async () => {
      target.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
    });

  function addElement<K extends keyof HTMLElementTagNameMap>(tag: K, parent: Node = document.body) {
    const el = document.createElement(tag);
    parent.appendChild(el);
    return el;
  }

  function openModal() {
    const modal = addElement("div");
    modal.setAttribute("aria-modal", "true");
    const input = addElement("input", modal);
    input.focus();
    return { modal, input };
  }

  beforeEach(async () => {
    vi.useFakeTimers();
    localStorage.clear();
    container = addElement("div");
    root = createRoot(container);
    await act(async () => root.render(<GuidedTour />));
  });

  afterEach(async () => {
    await act(async () => root.unmount());
    document.body.innerHTML = "";
    localStorage.clear();
    vi.useRealTimers();
  });

  it("opens on the first visit and focuses its card", async () => {
    await advance(800);
    expect(card()).not.toBeNull();
    expect(document.activeElement).toBe(card());
  });

  it("waits for an open modal dialog to close", async () => {
    const { modal, input } = openModal();
    await advance(4_000);
    expect(card()).toBeNull();
    expect(document.activeElement).toBe(input);

    modal.remove();
    await advance(800);
    expect(document.activeElement).toBe(card());
  });

  it("waits while the operator is typing in a field", async () => {
    const field = addElement("textarea");
    field.focus();
    await advance(4_000);
    expect(card()).toBeNull();

    field.blur();
    await advance(800);
    expect(card()).not.toBeNull();
  });

  it("ignores keys meant for a modal dialog opened over the tour", async () => {
    await advance(800);
    const { input } = openModal();
    await press("ArrowRight");
    await press("Escape");
    expect(card()?.getAttribute("aria-label")).toMatch(/step 1 /);
    expect(document.activeElement).toBe(input);
  });

  it("moves between steps with the arrow keys and keeps focus on the card", async () => {
    await advance(800);
    await press("ArrowRight");
    expect(card()?.getAttribute("aria-label")).toMatch(/step 2 /);
    await press("ArrowLeft");
    expect(card()?.getAttribute("aria-label")).toMatch(/step 1 /);
    expect(document.activeElement).toBe(card());
  });

  it("returns focus to the element that had it before the tour opened", async () => {
    const button = addElement("button");
    button.focus();
    await advance(800);
    expect(document.activeElement).toBe(card());
    await press("Escape");
    expect(card()).toBeNull();
    expect(document.activeElement).toBe(button);
    expect(localStorage.getItem(TOUR_KEY)).toBe("1");
  });
});
