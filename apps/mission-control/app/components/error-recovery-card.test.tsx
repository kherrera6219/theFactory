import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ErrorRecoveryCard } from "./error-recovery-card";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

describe("ErrorRecoveryCard", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
  });

  it("renders minimal alert card with default heading and omits optional sections", async () => {
    await act(async () => {
      root.render(<ErrorRecoveryCard message="Something failed." />);
    });

    const card = container.querySelector(".error-recovery-card");
    expect(card).not.toBeNull();
    expect(card?.classList.contains("panel")).toBe(true);
    expect(card?.getAttribute("role")).toBe("alert");
    expect(card?.getAttribute("aria-live")).toBe("assertive");
    expect(card?.querySelector("h1")?.textContent).toBe("Workspace Error");
    expect(card?.querySelector(".error-box")?.textContent).toBe("What happened: Something failed.");
    expect(card?.querySelector(".error-recovery-meta")).toBeNull();
    expect(card?.querySelector(".error-recovery-actions")).toBeNull();
  });

  it("renders remediation guidance, error metadata, and invokes retry/reload handlers", async () => {
    const onRetry = vi.fn();
    const onReload = vi.fn();

    await act(async () => {
      root.render(
        <ErrorRecoveryCard
          title="Connection Lost"
          message="Orchestrator unreachable."
          whatYouCanDo="Verify local stack health."
          errorCode="E_NET_503"
          referenceId="req-abc-123"
          onRetry={onRetry}
          onReload={onReload}
          retryLabel="Try Again"
          reloadLabel="Hard Reload"
        />,
      );
    });

    expect(container.querySelector("h1")?.textContent).toBe("Connection Lost");
    expect(container.textContent).toContain("What you can do: Verify local stack health.");
    expect(container.querySelector(".error-recovery-meta")?.textContent).toContain("Error code: E_NET_503");
    expect(container.querySelector(".error-recovery-meta")?.textContent).toContain("Reference ID: req-abc-123");

    const buttons = Array.from(
      container.querySelectorAll(".error-recovery-actions button"),
    ) as HTMLButtonElement[];
    expect(buttons).toHaveLength(2);
    expect(buttons[0].textContent).toBe("Try Again");
    expect(buttons[1].textContent).toBe("Hard Reload");

    await act(async () => {
      buttons[0].click();
      buttons[1].click();
    });

    expect(onRetry).toHaveBeenCalledTimes(1);
    expect(onReload).toHaveBeenCalledTimes(1);
  });

  it("renders only provided metadata fields and default button labels", async () => {
    const onRetry = vi.fn();

    await act(async () => {
      root.render(
        <ErrorRecoveryCard
          message="Digest error."
          referenceId="digest-99"
          onRetry={onRetry}
        />,
      );
    });

    const meta = container.querySelector(".error-recovery-meta");
    expect(meta).not.toBeNull();
    expect(meta?.textContent).not.toContain("Error code:");
    expect(meta?.textContent).toContain("Reference ID: digest-99");

    const retryBtn = container.querySelector(
      ".error-recovery-actions button",
    ) as HTMLButtonElement | null;
    expect(retryBtn?.textContent).toBe("Retry Page");
    expect(container.querySelectorAll(".error-recovery-actions button")).toHaveLength(1);
  });
});
