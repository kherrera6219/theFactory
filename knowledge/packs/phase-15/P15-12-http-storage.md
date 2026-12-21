# P15-12 · Choose storage rules for sensitive HTTP responses

**Suggested agent IDs** 54, 56, 59

**Deliverable** Response caching and application storage review

## Quick guidance

For sensitive HTTP responses, choose cache policy deliberately. A private response limits shared cache storage. No-cache ordinarily requires validation before reuse. No-store directs compliant HTTP caches not to store the response. Assess application persistence independently.

## How to apply it

1. Map each endpoint to content sensitivity, expected browser behavior and intermediary caching. Verify the effective response directives at the final client boundary. Treat public assets separately from personalized response bodies.
2. Review prior cached representations when policy changes. An updated response cannot establish that historical copies, offline application storage or generated files have disappeared. Test the application’s own state clearing on sign-out and account changes.

## Worked example

A customer preview must not be retained by HTTP caches. The service sets the agreed no-store response policy. A separate offline view still writes its own local copy, so the release needs an additional storage decision.

## Acceptance check

Inspect final response headers, repeat navigation and switch synthetic users. Confirm no prohibited result is displayed or retained through the tested storage paths.

## Reference

[IETF • RFC 9111 HTTP caching](https://www.rfc-editor.org/rfc/rfc9111.html)

Original theFactory guidance prepared 2026-12-21. Verify the target platform, authorized policy and applicable version. See the [pack guide](README.md).
