# P23-12 · Decide whether HTTPS policy can cover every subdomain

**Suggested agent IDs** 05, 54, 48

**Deliverable** HSTS host inventory and browser coverage decision

## Quick guidance

Decide when to expand browser HSTS coverage from one host to every subdomain and test the policy lifetime.

## Decision matrix

The web operations owner inventories child hosts, delegated sites, certificate renewal and HTTPS availability. Send Strict-Transport-Security over valid HTTPS. Evaluate coverage and recovery time together.

| Policy | Coverage | Constraint |
| --- | --- | --- |
| Host only | Browser remembers the issuing host | Child hosts need independent policy |
| includeSubDomains | Covers descendants once the browser learns the parent policy | Every affected host must support HTTPS |

## Worked example

A test portal supports HTTPS but an old training subdomain still offers only HTTP. Hold expansion. Use a separate controlled domain with all children ready and a five-minute test max-age. Load the parent over HTTPS in a clean browser profile without a preloaded policy.

## Acceptance check

Request an HTTP child URL and confirm the browser upgrades it before sending cleartext traffic. Repeat the host-only case with a fresh profile and isolate other automatic upgrades. Record policy, browser version, expiry and unresolved child owners.

## Reference

[MDN Strict-Transport-Security](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Strict-Transport-Security)
