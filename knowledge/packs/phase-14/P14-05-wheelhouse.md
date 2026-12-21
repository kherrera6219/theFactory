# P14-05 · Qualify a local Python wheelhouse with no registry access

**Suggested agent IDs** 39, 14, 48

**Deliverable** Offline wheel coverage report

## Quick guidance

Prepare an approved offline wheelhouse for the exact Python implementation, version, ABI and platform. Resolve transitive requirements in advance. Use local candidates with index access disabled and a network-denied clean test environment. A warm pip cache can hide missing files.

## How to apply it

1. Collect the pinned dependency set, integrity records and all platform-specific wheels. Inspect direct URLs and configuration overrides separately. Disabling index lookup alone cannot guarantee zero network use. Prefer a binary-only policy when local source builds are unsupported.
2. In an isolated disposable environment with no previous cache, use the selected interpreter and approved local directory. Record installed versions and verify a representative operation. Identify unavailable native prerequisites separately from a missing Python distribution.

## Worked example

The bundle includes a pure Python application wheel and only a Linux wheel for one extension. The Windows installation must report the missing compatible distribution before starting the helper.

## Acceptance check

A complete bundle installs and starts with egress denied. Omitting one transitive wheel fails locally with an identifiable requirement and no fallback download.

## Reference

[pip • pip install](https://pip.pypa.io/en/stable/cli/pip_install/)

Original theFactory guidance prepared 2026-12-21. Match the reference to the installed target before relying on it. See the [pack guide](README.md).
