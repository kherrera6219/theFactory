# P23-14 · Draw the boundary between data keys and wrapping keys

**Suggested agent IDs** 05, 44, 45

**Deliverable** Cloud KMS envelope data flow and failure rehearsal

## Quick guidance

Map application data keys, Cloud KMS wrapping keys and the storage boundary for envelope encryption with an explicit outage policy.

## Reference architecture

Use envelope encryption when application data stays local and Google Cloud KMS manages the wrapping key. The platform owner grants the workload only the required key operations. An approved library handles the data encryption key in application memory. Cloud KMS wraps that key. Store the wrapped key, wrapping key reference, format version and encrypted payload together.

## Worked example

A document worker writes synthetic invoice I9. Its storage adapter publishes the complete envelope atomically. A fresh authorized worker retrieves the envelope, requests unwrapping through Cloud KMS and passes the result to the library for local decryption. Storing an unwrapped key beside the document would collapse the access boundary.

## Acceptance check

Verify a successful read, then simulate unavailable KMS on a cold reader without cached keys. Require a controlled unavailable response. On a failed write, verify no plaintext fallback or partial record appears. Save operation outcomes and fixture IDs only.

## Reference

[Google Cloud KMS Envelope encryption](https://docs.cloud.google.com/kms/docs/envelope-encryption)
