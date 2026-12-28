import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ErrorRecoveryCard } from "./error-recovery-card";
import { LOCALE_STORAGE_KEY, LocaleProvider } from "./locale-provider";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

describe("ErrorRecoveryCard", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    window.localStorage.clear();
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
    window.localStorage.clear();
  });

  it("renders localized labels, metadata, and triggers retry/reload handlers", async () => {
    const onRetry = vi.fn();
    const onReload = vi.fn();

    await act(async () => {
      root.render(
        <LocaleProvider>
          <ErrorRecoveryCard
            message="Gateway returned 503."
            whatYouCanDo="Restart the runtime stack and try again."
            errorCode="GATEWAY_UNAVAILABLE"
            referenceId="ref-999"
            onRetry={onRetry}
            onReload={onReload}
          />
        </LocaleProvider>,
      );
    });

    expect(container.querySelector("h1")?.textContent).toBe("Workspace Error");
    expect(container.textContent).toContain("What happened:");
    expect(container.textContent).toContain("Gateway returned 503.");
    expect(container.textContent).toContain("What you can do:");
    expect(container.textContent).toContain("GATEWAY_UNAVAILABLE");
    expect(container.textContent).toContain("ref-999");

    const buttons = Array.from(container.querySelectorAll("button"));
    expect(buttons.map((b) => b.textContent)).toEqual(["Retry Page", "Reload Page"]);

    await act(async () => {
      buttons[0]?.click();
      buttons[1]?.click();
    });
    expect(onRetry).toHaveBeenCalledTimes(1);
    expect(onReload).toHaveBeenCalledTimes(1);
  });

  it("renders localized Spanish copy, headingLevel=h2, and omits optional sections when unset", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "es");

    await act(async () => {
      root.render(
        <LocaleProvider>
          <ErrorRecoveryCard headingLevel="h2" message="Fallo de red." />
        </LocaleProvider>,
      );
    });

    expect(container.querySelector("h2")?.textContent).toBe("Error del espacio de trabajo");
    expect(container.textContent).toContain("Qué ocurrió:");
    expect(container.querySelectorAll("button").length).toBe(0);
    expect(container.querySelector(".error-recovery-meta")).toBeNull();
  });
});
