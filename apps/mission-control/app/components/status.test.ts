import { describe, expect, it } from "vitest";

import { extractStatusLabel } from "./status";

describe("extractStatusLabel", () => {
  it("ignores boolean false children from conditional JSX expressions", () => {
    expect(extractStatusLabel([false, false, "Live", false, false])).toBe("Live");
    expect(extractStatusLabel([false, null, undefined, false])).toBe("");
    expect(extractStatusLabel("Offline")).toBe("Offline");
    expect(extractStatusLabel(42)).toBe("42");
  });
});
