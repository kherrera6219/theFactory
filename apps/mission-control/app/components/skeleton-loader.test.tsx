import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { SkeletonLoader } from "./skeleton-loader";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

describe("SkeletonLoader", () => {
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

  it("renders default panel variant with accessible status semantics", async () => {
    await act(async () => {
      root.render(<SkeletonLoader />);
    });

    const region = container.querySelector(".skeleton-region");
    expect(region).not.toBeNull();
    expect(region?.getAttribute("role")).toBe("status");
    expect(region?.getAttribute("aria-busy")).toBe("true");
    expect(region?.getAttribute("aria-live")).toBe("polite");
    expect(container.querySelector(".sr-only")?.textContent).toBe("Loading workspace...");
    expect(container.querySelectorAll(".skeleton-line")).toHaveLength(4);
    expect(container.querySelector(".skeleton-stack")?.getAttribute("aria-hidden")).toBe("true");
  });

  it("supports custom label, className, and list variant", async () => {
    await act(async () => {
      root.render(
        <SkeletonLoader
          label="Loading missions..."
          variant="list"
          lines={2}
          className="custom-skeleton"
        />,
      );
    });

    const region = container.querySelector(".skeleton-region");
    expect(region?.classList.contains("custom-skeleton")).toBe(true);
    expect(container.querySelector(".sr-only")?.textContent).toBe("Loading missions...");
    expect(container.querySelectorAll(".skeleton-card")).toHaveLength(2);
    expect(container.querySelector(".skeleton-list")?.getAttribute("aria-hidden")).toBe("true");
    expect(container.querySelector(".skeleton-grid")).toBeNull();
  });

  it("renders cards variant inside skeleton-grid and clamps lines to at least 1", async () => {
    await act(async () => {
      root.render(<SkeletonLoader variant="cards" lines={0} />);
    });

    const grid = container.querySelector(".skeleton-grid");
    expect(grid).not.toBeNull();
    expect(grid?.getAttribute("aria-hidden")).toBe("true");
    expect(grid?.querySelectorAll(".skeleton-card")).toHaveLength(1);
    expect(grid?.querySelectorAll(".skeleton-line")).toHaveLength(3);
  });

  it("renders requested count for cards variant", async () => {
    await act(async () => {
      root.render(<SkeletonLoader variant="cards" lines={3} />);
    });

    expect(container.querySelectorAll(".skeleton-grid .skeleton-card")).toHaveLength(3);
    expect(container.querySelectorAll(".skeleton-grid .skeleton-line")).toHaveLength(9);
  });
});
