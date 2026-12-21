import { describe, expect, it } from "vitest";

import { GET } from "./route";

describe("mission-control health route", () => {
  it("returns 200 ok status for health probes", async () => {
    const response = await GET();
    expect(response.status).toBe(200);
    expect(response.headers.get("Cache-Control")).toBe("no-store");
    await expect(response.json()).resolves.toEqual({
      ok: true,
      status: "ok",
      service: "mission-control",
    });
  });
});
