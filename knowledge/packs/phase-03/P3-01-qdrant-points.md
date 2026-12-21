# P3-01 · Verify a Qdrant write end to end

**Suggested agent IDs** 06, 44

**Deliverable** Vector write and read-back receipt

## Quick guidance

For Qdrant point IDs use a supported UUID or unsigned 64-bit integer. Derive a stable ID from the authorized scope, immutable document revision, chunk and embedding profile. Verify the stored payload and search visibility independently. A successful database write alone cannot prove vector retrieval.

## How to apply it

1. Use an unambiguous canonical encoding of the key fields. Keep the human-readable document ID in payload metadata. For deterministic UUIDs, fix the namespace and encoding. Compare the existing identity before an upsert. Stop on a conflicting identity instead of replacing unrelated content.
2. Check the collection vector dimensions, distance metric and model profile. Confirm the write completes, fetch the point by ID and compare scope, document revision, chunk digest and profile. Track pending indexing separately from a rejected write.
3. Run a known query within the authorized snapshot and a negative query in a separate project. Recheck permissions against the authoritative record before returning content. Retry a transient failure with the same ID. Fix invalid input before resubmitting a rejected request.

## Worked example

A descriptive key such as projectA:planning_discovery is useful metadata but invalid as a Qdrant point ID. Map it to the stable UUID, write the same fixture twice, then add a second revision. Expect one point for the first revision and another for the second.

## Acceptance check

Repeated ingestion of unchanged content adds no duplicate point. The new revision has a distinct identity. An unrelated project receives neither text nor identifiers.

## References

- [Qdrant • Points](https://qdrant.tech/documentation/concepts/points/)

Original theFactory guidance reviewed 2026-12-20. Recheck applicable versions and usage fields before a provider or platform change. See the [pack index](README.md).
