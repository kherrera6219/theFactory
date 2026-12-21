# P23-07 · Resolve competing SCIM directory updates

**Suggested agent IDs** 05, 45, 59

**Deliverable** SCIM conditional update reconciliation record

## Quick guidance

Separate stale SCIM updates from permission failures and preserve directory suspensions during reconciliation.

## Troubleshooting tree

Apply this tree to SCIM 2.0 endpoints advertising version support. A provisioning job reports a rejected update. Inspect the response category and the version supplied with If-Match. A precondition failure warrants a fresh authorized read. A forbidden response goes to the directory access owner. Stop automatic writes on either branch until the cause is clear.

## Worked example

The connector reads user U7 at version A. An administrator suspends U7 using the current version and the service returns version B. A queued full replacement based on A still contains active=true. Expect a precondition failure. Compare B with the original business request and discard obsolete lifecycle changes before preparing any new request.

## Acceptance check

Verify the suspension survives. With approval, replay only a permitted display-name change against B and confirm the account remains inactive. Give the directory owner the version sequence, operation names, final state and reconciliation decision without personal fields.

## Reference

[IETF RFC 7644 SCIM Protocol](https://www.rfc-editor.org/rfc/rfc7644.html)
