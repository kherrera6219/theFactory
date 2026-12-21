# P16-12 · Recover an exact version of a stored artifact

**Suggested agent IDs** 55, 11, 07

**Deliverable** Version-specific recovery receipt

## Quick guidance

For versioned object storage, identify the intended object key and version ID from a trusted release receipt. Retrieve that exact version into an isolated destination and verify its digest, metadata and readability before considering restoration to service.

## How to apply it

1. Confirm versioning was available when the object was written, required versions still exist and the recovery role has approved access. Check storage class and encryption dependencies. Verify version APIs on the deployed S3-compatible backend before assuming Amazon S3 behavior.
2. Compare the retrieved bytes against a separately recorded digest. Validate content type and the application’s ability to open the artifact. Preserve intervening versions. Treat making any recovered object current as a separate authorized change.

## Worked example

Two packages share a filename. The newest was uploaded incorrectly. The earlier release receipt names a version ID and digest. A test download by version matches the known package, while downloading by key alone returns the wrong bytes.

## Acceptance check

Verify correct and incorrect versions, a missing version and a matching filename with a different digest. No live object is overwritten during the rehearsal.

## Reference

[Amazon S3 • Restoring previous versions](https://docs.aws.amazon.com/AmazonS3/latest/userguide/RestoringPreviousVersions.html)

Original theFactory guidance prepared 2026-12-21. Check the actual platform and version before use. See the [pack guide](README.md).
