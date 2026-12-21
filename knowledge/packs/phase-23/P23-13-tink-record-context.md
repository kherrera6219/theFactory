# P23-13 · Bind encrypted records to their intended metadata

**Suggested agent IDs** 05, 45, 47

**Deliverable** Tink associated-data specification and record isolation tests

## Quick guidance

Use the Tink AEAD interface to bind a stored encrypted record to stable, nonsecret identity metadata.

## Implementation pattern

Apply this pattern when a record must remain tied to its intended location even after storage moves. The storage owner selects the approved Tink AEAD primitive through the managed key provider. Specify a versioned associated-data encoding shared by writers and readers. Associated data remains visible, so exclude sensitive fields. Obtain identifiers from the authorized lookup context.

## Worked example

For synthetic record 42 in partition 7, encode the fixed ASCII label v1/7/42 with canonical decimal IDs. Supply those bytes to the library on both write and read. A display name would be a poor substitute because a rename changes the required bytes. Keep older encoding versions available during migration.

## Acceptance check

Round-trip a synthetic value and compare it in memory. Read the same ciphertext with v1/7/43 and expect a handled authentication failure without data release. Record library version, fixture labels and outcomes. Keep plaintext and key material out of receipts.

## Reference

[Google Tink Authenticated Encryption with Associated Data](https://developers.google.com/tink/aead)
