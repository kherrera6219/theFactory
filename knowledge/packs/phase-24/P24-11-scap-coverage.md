# P24-11 · Separate SCAP benchmark coverage from manual STIG evidence

**Suggested agent IDs** 08, 60, 05

**Deliverable** Benchmark coverage reconciliation

## Quick guidance

Reconcile the applicable guide with the exact automated benchmark. NIST SP 800-126 Rev. 3 describes SCAP 1.3 result processing. Preserve original statuses and distinguish unchecked rules from assessed outcomes.

## Quality scorecard
The assessment lead compares unique rule IDs in a fictional approved guide with a saved result set. First confirm platform, version, release and profile. Reject mismatched sets before counting.

| Measure | Synthetic result | Review criterion |
|---|---|---|
| Guide population | 12 | Every ID accounted for once |
| Approved exclusions | 2 | Each has an applicability rationale |
| Automated decisions | 7 passes and 1 failure | Preserve the finding |
| Remaining applicable rules | 1 unchecked and 1 manual-only | Assign both to reviewers |

Automated decision coverage is 8 of 10 applicable rules. This metric says nothing about whether the failed rule has been resolved.

## Acceptance check

Reconcile all 12 identifiers to the original evidence. Reject a report that counts unchecked as pass. Record tool version and manual evidence owner. Verify the actual DISA guide and benchmark before operational use.

## Reference

[NIST SP 800-126 Rev. 3 - SCAP 1.3 specification](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-126r3.pdf)
