# P20-03 · Choose a Next.js server or client component

**Suggested agent IDs** 15, 44

**Deliverable** Decision matrix for Next.js Server and Client Components

## Quick guidance

For Next.js 16 App Router, put interactive state and browser APIs behind the smallest useful client boundary. Keep server-only dependencies on the server. Pass client components only supported serializable data intended for display.

## Decision matrix

Place a Next.js 16 App Router interaction boundary and verify serialized props contain only display data.

| Choice | When to choose it and what to verify |
|---|---|
| Alternative A | **Server component.** Prefer for server data reads and rendering with no browser-only interaction. It keeps server dependencies out of the client module graph. |
| Alternative B | **Client component.** Choose for event handlers or local input state. Its imports affect the client bundle. Moving the whole route adds unnecessary dependencies when only one widget needs interaction. |

## Worked example

A server page reads approved inventory rows and maps them to public display fields. A client widget filters those rows. The server retains the repository client and internal audit notes.

## Acceptance check

Inspect the client bundle and serialized payload using synthetic records. Confirm the filter works after hydration and excluded fields are absent. A hidden field in rendered markup is still a disclosure.

## Reference

[Next.js Server and Client Components](https://nextjs.org/docs/app/getting-started/server-and-client-components)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
