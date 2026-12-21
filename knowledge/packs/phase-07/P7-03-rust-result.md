# P7-03 · Design Rust ownership and recoverable errors

**Suggested agent IDs** 22

**Deliverable** Ownership contract and error variant tests

## Quick guidance

Use Rust borrowing for temporary access and owned data when results must outlive the source. Return Result for recoverable failures and Option for expected absence. Define the trait boundary around caller needs. Keep parsing tests separate from external I/O.

## How to apply it

Document whether the return value borrows its input. Avoid copying an entire buffer to satisfy a single long-lived field. Give errors meaningful variants and preserve useful context without leaking private input. Use propagation only where the caller can interpret the resulting error.

## Worked example

A streaming reader reuses a line buffer. A record held after the next read needs owned retained fields. A blank optional value is absent, while an invalid numeric field is an error with a row number.

## Acceptance check

Process two records using one temporary buffer. Confirm retained values are independent. Test absence, malformed data and a reader failure separately. Invalid user input must not cause a panic.

## References

- [Rust • The Rust Book](https://doc.rust-lang.org/book/)
- [Focused reference](https://doc.rust-lang.org/book/ch09-02-recoverable-errors-with-result.html)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
