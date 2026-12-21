# P20-04 · Select a Next.js cache invalidation strategy after editing

**Suggested agent IDs** 15, 45

**Deliverable** Decision matrix for Next.js revalidation

## Quick guidance

For Next.js 16 App Router tagged cache entries, choose the post-mutation freshness contract explicitly. Use updateTag in a Server Action for immediate read-your-writes. Use revalidateTag with the max profile for background refresh when stale reads are acceptable.

## Decision matrix

Compare immediate read-your-writes and deferred refresh in Next.js 16 with a two-reader result trace.

| Choice | When to choose it and what to verify |
|---|---|
| Alternative A | **Immediate.** A writer must observe the committed revision on the next relevant read. Expire the matching tag after commit. Account for a blocking fresh read and confirm the data source itself is current. |
| Alternative B | **Deferred.** A dashboard permits a stale first result while revalidation runs. A route handler can trigger this policy. Record the tolerated stale interval separately because background refresh alone supplies no fixed deadline. |

## Worked example

After an adjustment from 10 to 12, the editing workflow must show 12. A separate trend chart may display its prior aggregate briefly. Use distinct cache identities for the two requirements.

## Acceptance check

Trace the first post-save read and the subsequent dashboard refresh against a revisioned fixture. Check both caller contexts and confirm an unrelated product remains cached.

## Reference

[Next.js revalidation](https://nextjs.org/docs/app/getting-started/revalidating)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
