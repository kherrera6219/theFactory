# P25-12 · Translate a mainframe commit interval into Spring Batch chunks

**Suggested agent IDs** 70, 26, 47

**Deliverable** Chunk restart timeline with committed rows and external effect identities

## Quick guidance

Map a legacy mainframe commit interval to Spring Batch chunk transactions. Verify restart position and external effect deduplication using a controlled failure inside the second chunk.

## Migration mapping

Read the source program's checkpoint logic to determine whether the interval counts inputs or successful writes. For a one-to-one feed with no filtering, use the same read count as the chunk size. Couple business writes, checkpoint updates and pending notification records in a shared transaction. Assign each notification a stable business key and require the recipient to deduplicate retries.

## Worked example

A batch commits every three rows. With input IDs one through seven, force a writer exception after staging row five. Rows one through three must remain committed. Restart the same job instance against the unchanged file, resume at row four and commit the final one-row chunk.

## Acceptance check

Compare source and Spring Batch commit sets, restart offsets and recipient confirmations. Replay one notification after losing its acknowledgment. Block approval if a duplicate effect occurs or skipped records change the checkpoint meaning.

## Reference

[Spring Batch • Chunk-oriented processing](https://docs.spring.io/spring-batch/reference/step/chunk-oriented-processing.html)
