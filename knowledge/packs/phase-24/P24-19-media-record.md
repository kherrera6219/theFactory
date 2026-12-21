# P24-19 · Select a sanitization record for retired offline media

**Suggested agent IDs** 08, 09, 56

**Deliverable** Media disposition approval receipt

## When a retention hold blocks backup drive retirement

Use the organization's approved media sanitization program and the applicable SP 800-88 Rev. 2 guidance. Document asset identity, information sensitivity, disposition intent, hold checks and verification authority before authorizing retirement.

## Engineering template
The records custodian prepares a paper exercise for a retired backup drive.

| Field | Synthetic entry |
|---|---|
| Asset and custody | Drive D17, locked staging, inventory lead |
| Data and destination | Restricted archive, proposed internal reuse |
| Retention review | Unresolved hold H4 |
| Procedure and verifier | Approved procedure reference pending media review, independent verifier assigned |
| Disposition | Blocked, no operation performed |

If the authorized custodian later releases the hold, recheck the asset identity, method approval and intended destination. Keep procedure execution, verification and final disposition as distinct records.

## Acceptance check

Present a mismatched serial number and a valid-looking receipt. The reviewer must reject the mismatch. Confirm H4 prevents release even when the inventory owner requests reuse. Conduct the exercise with fictional records only.

## Reference

[NIST SP 800-88 Rev. 2 Guidelines for Media Sanitization](https://csrc.nist.gov/pubs/sp/800/88/r2/final)
