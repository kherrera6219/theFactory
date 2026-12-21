# P15-14 · Constrain browser connection destinations by policy

**Suggested agent IDs** 54, 05, 48

**Deliverable** Browser destination inventory and enforcement checks

## Quick guidance

Use the Content Security Policy connect-src directive to restrict supported browser script connections to approved origins. Inventory fetch, WebSocket, EventSource and beacon traffic. Enforce server-side and native process egress through separate controls.

## How to apply it

1. Record each required scheme, host, port and purpose for the deployment. Include live event streams and offline behavior. Verify how the target browser treats same-origin and WebSocket schemes. Keep development-only endpoints out of the release policy.
2. Exercise the intended browser workflow using authorized local test origins. Check that enforcement is active rather than report-only. Inspect blocked-call behavior and any fallback destinations. Review other resource categories under their applicable policies.

## Worked example

The dashboard loads through its approved API origin but loses its progress stream. Check the actual EventSource destination against the release policy. Add only an independently approved endpoint if required.

## Acceptance check

An approved synthetic stream works, a disallowed test origin receives no connection and the UI reports the blocked feature. Record which native and backend requests remain outside browser policy.

## Reference

[MDN • CSP connect-src](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Security-Policy/connect-src)

Original theFactory guidance prepared 2026-12-21. Verify the target platform, authorized policy and applicable version. See the [pack guide](README.md).
