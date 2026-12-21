# P23-15 · Constrain managed key use by encryption context

**Suggested agent IDs** 05, 08, 45

**Deliverable** AWS KMS context policy cases and audit field review

## Quick guidance

Test AWS KMS encryption context policy separately from exact context matching on symmetric decryption.

## Acceptance criteria library

For symmetric encryption keys in AWS KMS, the key policy owner approves nonsecret context fields and defines which workload may use them. Treat names and values as observable in audit logs. Capture the exact case-sensitive key and value pairs for each fixture. Exclude customer names, personal identifiers and account content.

## Worked example

A reporting worker may use purpose=summary. Its synthetic encryption request also carries batch=B7. The matching decrypt request succeeds regardless of pair order. Change purpose to a value outside the approved policy and verify authorization fails. Separately, keep the permitted purpose and change only the unrestricted batch value to B8. The original ciphertext must fail the context check.

## Acceptance check

Confirm neither failed operation returns plaintext. Compare sanitized CloudTrail fixtures with the approved field list and record authorization versus context failure separately. Hold deployment if operators cannot explain an exposed field or a successful mismatched read.

## Reference

[AWS KMS Encryption context](https://docs.aws.amazon.com/kms/latest/developerguide/encrypt_context.html)
