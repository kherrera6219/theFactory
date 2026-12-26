import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ErrorBoundary } from "./error-boundary";
import { LOCALE_STORAGE_KEY, LocaleProvider } from "./locale-provider";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function Boom({ message }: { message: string }): never {
  throw new Error(message);
}

describe("ErrorBoundary", () => {
  let container: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    container = document.createElement("div");
    document.body.appendChild(container);
    root = createRoot(container);
    window.localStorage.clear();
    document.documentElement.lang = "en";
    document.documentElement.dir = "ltr";
    vi.spyOn(console, "error").mockImplementation(() => {});
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
    window.localStorage.clear();
    document.documentElement.lang = "en";
    document.documentElement.dir = "ltr";
    vi.restoreAllMocks();
  });

  it("sanitizes file paths and URLs in caught error messages", async () => {
    await act(async () => {
      root.render(
        <ErrorBoundary>
          <Boom message="Failed reading C:\\Users\\secret\\file.ts from https://internal.local:8443/token" />
        </ErrorBoundary>,
      );
    });

    const text = container.textContent ?? "";
    expect(text).toContain("Panel Error");
    expect(text).toContain("[path]");
    expect(text).toContain("[url]");
    expect(text).not.toContain("C:\\Users\\secret\\file.ts");
    expect(text).not.toContain("https://internal.local:8443/token");
  });

  it("renders custom fallback when provided", async () => {
    await act(async () => {
      root.render(
        <ErrorBoundary fallback={<div>Custom fallback</div>}>
          <Boom message="kaboom" />
        </ErrorBoundary>,
      );
    });

    expect(container.textContent).toBe("Custom fallback");
  });

  it("renders localized headings and retry label inside LocaleProvider", async () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "es");

    await act(async () => {
      root.render(
        <LocaleProvider>
          <ErrorBoundary>
            <Boom message="boom" />
          </ErrorBoundary>
        </LocaleProvider>,
      );
    });

    expect(container.querySelector(".error-boundary-fallback-title")?.textContent).toBe(
      "Error del panel",
    );
    expect(container.querySelector(".error-boundary-fallback-detail")?.textContent).toContain(
      "Ocurrió un error al cargar este panel.",
    );
    expect(container.querySelector(".error-boundary-fallback-retry")?.textContent).toBe(
      "Reintentar",
    );
  });

  it("uses semantic design-token classes instead of unstyled Tailwind classes and resets on Retry", async () => {
    let shouldThrow = true;
    function MaybeBoom() {
      if (shouldThrow) {
        throw new Error("temporary failure");
      }
      return <div>Recovered panel</div>;
    }

    await act(async () => {
      root.render(
        <ErrorBoundary>
          <MaybeBoom />
        </ErrorBoundary>,
      );
    });

    const fallback = container.querySelector(".error-boundary-fallback");
    expect(fallback).not.toBeNull();
    expect(fallback?.getAttribute("role")).toBe("alert");
    expect(container.querySelector(".error-boundary-fallback-title")?.textContent).toBe(
      "Panel Error",
    );
    expect(container.querySelector(".error-boundary-fallback-detail")).not.toBeNull();
    expect(container.innerHTML).not.toContain("bg-slate-900");
    expect(container.innerHTML).not.toContain("text-red-400");

    shouldThrow = false;
    const retryButton = container.querySelector(
      ".error-boundary-fallback-retry",
    ) as HTMLButtonElement | null;
    expect(retryButton).not.toBeNull();

    await act(async () => {
      retryButton?.click();
    });

    expect(container.textContent).toBe("Recovered panel");
  });
});
