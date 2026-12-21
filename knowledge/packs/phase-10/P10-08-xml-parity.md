# P10-08 · Compare XML serialization with an explicit canonicalization policy

**Suggested agent IDs** 59, 46, 10

**Deliverable** XML comparison profile and differing node

## Quick guidance

Agree whether XML parity concerns bytes, a named canonical form or business values. Pin the canonicalization algorithm and comment treatment. Preserve original bytes and treat namespace, mixed content and whitespace decisions explicitly.

## How to apply it

1. Use an approved parser with external resource loading disabled. Record parse failures separately. Request self-contained fixtures for unsupported external declarations.
2. Apply the same canonicalization to both trees. Prefix and whitespace changes may remain. Where consumers compare expanded names or typed values, document a separate schema-aware comparison.

## Worked example

Two exports reverse attribute order and use different empty-element spellings. Canonical comparison can reconcile those differences. A changed quantity in element text must still fail.

## Acceptance check

Exercise reordered attributes, changed namespace URI and significant text whitespace. Preserve byte comparisons where the receiving interface depends on exact serialization.

## Reference

[W3C • Canonical XML 1.1](https://www.w3.org/TR/xml-c14n11/)

Original theFactory guidance prepared 2026-12-21. Comparison policies and examples are local recommendations. See the [pack guide](README.md).
