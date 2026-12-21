# P20-12 · Choose named or typed HTTP clients in .NET

**Suggested agent IDs** 27, 59

**Deliverable** Decision matrix for Microsoft IHttpClientFactory

## Quick guidance

For .NET 10 IHttpClientFactory, choose named clients for centrally configured destinations selected at runtime or typed clients for strongly defined integration behavior. Keep transport configuration, client lifetimes and request-specific headers separate.

## Decision matrix

Match .NET 10 client lifetime and configuration to callers and verify two external services receive distinct requests.

| Choice | When to choose it and what to verify |
|---|---|
| Alternative A | **Named.** Resolve a known destination by a controlled name from the factory. Useful for a singleton that creates clients when needed. Check misspelled names and keep the allowed set bounded. |
| Alternative B | **Typed.** Inject a short-lived domain wrapper with specific operations and configured transport. Avoid capturing a transient typed client in a singleton that could retain obsolete transport state. |

## Worked example

A background dispatcher selects either of two known report destinations by name. A short-lived inventory adapter exposes one typed operation. Each uses a fake handler that identifies the expected base address.

## Acceptance check

Alternate destinations and synthetic request identifiers. Confirm no cross-request header leakage and verify replacement configuration reaches newly created clients under the chosen lifetime policy.

## Reference

[Microsoft IHttpClientFactory](https://learn.microsoft.com/en-us/dotnet/core/extensions/httpclient-factory)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
