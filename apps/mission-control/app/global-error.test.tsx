import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import GlobalError from "./global-error";
import { ApiError } from "./lib/api/http";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

describe("GlobalError", () => {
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

  it("displays sanitized error message, error digest as Reference ID, and invokes reset on retry", async () => {
    const reset = vi.fn();
    const error = Object.assign(
      new Error("Crashed loading C:\\Users\\dev\\secret.env from https://internal.local/api"),
      { digest: "NEXT_DIGEST_ABC123" },
    );

    await act(async () => {
      root.render(<GlobalError error={error} reset={reset} />);
    });

    const text = container.textContent ?? "";
    expect(text).toContain("Application Error");
    expect(text).toContain("[path]");
    expect(text).toContain("[url]");
    expect(text).not.toContain("C:\\Users\\dev\\secret.env");
    expect(text).not.toContain("https://internal.local/api");
    expect(text).toContain("Reference ID:");
    expect(text).toContain("NEXT_DIGEST_ABC123");

    const retryButton = Array.from(container.querySelectorAll("button")).find((btn) =>
      btn.textContent?.includes("Retry Application"),
    );
    expect(retryButton).toBeDefined();

    await act(async () => {
      retryButton!.click();
    });
    expect(reset).toHaveBeenCalledTimes(1);
  });

  it("omits Reference ID when error.digest is undefined and falls back for empty messages", async () => {
    const reset = vi.fn();
    const error = new Error("") as Error & { digest?: string };

    await act(async () => {
      root.render(<GlobalError error={error} reset={reset} />);
    });

    const text = container.textContent ?? "";
    expect(text).toContain("Application Error");
    expect(text).toContain("An unexpected error occurred.");
    expect(text).not.toContain("Reference ID:");
    expect(text).not.toContain("Error code:");
  });

  it("renders ApiError errorCode and prefers correlationId over error.digest", async () => {
    const reset = vi.fn();
    const error = Object.assign(
      new ApiError("Gateway unavailable", 503, {
        errorCode: "LOCAL_RUNTIME_UNREACHABLE",
        recoveryAction: "Start Docker and retry.",
        correlationId: "corr-xyz-789",
      }),
      { digest: "DIGEST_FALLBACK" },
    );

    await act(async () => {
      root.render(<GlobalError error={error} reset={reset} />);
    });

    const text = container.textContent ?? "";
    expect(text).toContain("Error code:");
    expect(text).toContain("LOCAL_RUNTIME_UNREACHABLE");
    expect(text).toContain("Start Docker and retry.");
    expect(text).toContain("Reference ID:");
    expect(text).toContain("corr-xyz-789");
    expect(text).not.toContain("DIGEST_FALLBACK");
  });
});
