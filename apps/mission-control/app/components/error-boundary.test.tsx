import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ErrorBoundary } from "./error-boundary";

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
    vi.spyOn(console, "error").mockImplementation(() => {});
  });

  afterEach(async () => {
    await act(async () => {
      root.unmount();
    });
    container.remove();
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
});
