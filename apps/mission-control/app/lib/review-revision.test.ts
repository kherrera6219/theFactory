import { describe, expect, it } from "vitest";
import { ApiError } from "./api/http";
import {
  describeReviewFailure,
  describeRevisionResult,
  isUnknownReviewOutcome,
} from "./review-revision";

describe("describeRevisionResult", () => {
  it("claims a QC pass only when QC passed", () => {
    expect(describeRevisionResult({ qc_verdict: "PASS", new_artifact_digest: "abcdef1234567890" })).toBe(
      "Revision applied (abcdef123456). Runtime QC passed. Review it before accepting.",
    );
    for (const report of [undefined, {}, { qc_verdict: "SKIPPED" }]) {
      expect(describeRevisionResult(report)).toContain("runtime QC did not run");
    }
  });

  it("does not call a failed revision applied", () => {
    const text = describeRevisionResult({ qc_verdict: "FAIL" });
    expect(text).toContain("runtime QC returned FAIL");
    expect(text).not.toContain("applied");
  });
});

describe("review failures", () => {
  it("treats timeouts as unknown and says the revision may still be running", () => {
    for (const status of [408, 504]) {
      const err = new ApiError("The local runtime took too long to respond.", status);
      expect(isUnknownReviewOutcome(err)).toBe(true);
      expect(describeReviewFailure(err)).toContain("may still be running");
    }
  });

  it("shows the server's reason for a definite rejection", () => {
    const err = new ApiError("The specialist model made no change.", 409);
    expect(isUnknownReviewOutcome(err)).toBe(false);
    expect(describeReviewFailure(err)).toBe("The specialist model made no change.");
    expect(describeReviewFailure("boom")).toBe("Failed to apply review revisions.");
  });
});
