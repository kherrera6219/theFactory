# P15-13 · Prevent private navigation details from leaving a page

**Suggested agent IDs** 54, 56, 42

**Deliverable** Navigation disclosure and referrer matrix

## Quick guidance

Select a Referrer-Policy appropriate to the information in page URLs. Keep sensitive values out of URLs wherever possible. Evaluate same-origin and cross-origin navigation separately. Check document-wide defaults and link-level exceptions.

## How to apply it

1. Inventory support links, redirects and third-party resources on a private screen. Identify any path or query component that contains sensitive context. Choose whether the destination needs no referrer or just origin information.
2. Use local synthetic destinations and a test browser to observe the resulting request headers. Review elements overriding the default policy. Remember that referrer controls do not remove private data deliberately placed in the destination URL or sent in an application request.

## Worked example

A project review screen opens external help. The destination needs no customer context. Use an approved no-referrer behavior and a generic help URL. Verify internal navigation still behaves as intended.

## Acceptance check

A marker in the synthetic origin path never reaches the external help destination. Confirm the outcome for ordinary links, redirects and embedded resource requests.

## Reference

[MDN • Referrer-Policy](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Referrer-Policy)

Original theFactory guidance prepared 2026-12-21. Verify the target platform, authorized policy and applicable version. See the [pack guide](README.md).
