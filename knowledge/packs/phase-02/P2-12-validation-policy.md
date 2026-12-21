# P2-12 · Separate input validation from authorization

**Suggested agent IDs** 05, 44, 10

**Deliverable** Input rules and permission test matrix

## Quick guidance

For each input boundary, specify allowed structure, size and semantic constraints. Validate in the trusted component before state changes. Check authorization independently, use safe output handling and record rejection behavior without exposing private payloads.

## How to apply it

1. Map input sources such as files, forms, messages and external APIs. Define the accepted encoding, field types, length limits, required fields and domain rules. Treat client checks as user feedback and repeat authoritative validation at the trusted boundary.
2. Distinguish valid syntax from a valid business operation. Check permission for the requested resource and action even when the payload is well formed. Keep validation separate from parameterized data access and context-appropriate output encoding.
3. Use synthetic fixtures for empty, oversized, unsupported and inconsistent values. Check that failure leaves protected state unchanged. Return a useful field or row label and a safe reason. Avoid logging raw records, credentials or session material.

## Worked example

A ledger preview accepts a well-formed USD amount. A valid-looking currency outside the approved set still fails the business rule. A preview-only operator cannot post the batch even when every field is valid.

## Acceptance check

Verify a valid preview, malformed field, unsupported currency and denied posting independently. The last three must not commit changes or disclose the source record.

## References

- [OWASP • Cheat Sheet Series](https://cheatsheetseries.owasp.org/)
- [OWASP input validation](https://cheatsheetseries.owasp.org/cheatsheets/Input_Validation_Cheat_Sheet.html)

Original theFactory guidance reviewed 2026-12-20. Check the target version before applying these recommendations. See the [pack index](README.md).
