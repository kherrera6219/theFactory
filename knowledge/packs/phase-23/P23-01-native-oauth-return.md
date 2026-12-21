# P23-01 · Select a native desktop sign-in return path

**Suggested agent IDs** 05, 48, 58

**Deliverable** Desktop redirect selection and callback test record

## Quick guidance

Choose a desktop OAuth redirect route by comparing OS ownership verification and loopback listener support. Exercise a public client with an external browser and PKCE.

## Decision matrix

The desktop owner registers a public client and uses the platform OAuth library for authorization code flow with PKCE and transaction state. Launch the system browser. Evaluate each operating system separately.

| Route | Prerequisite | Operational cost |
| --- | --- | --- |
| Claimed HTTPS | OS verifies domain association with the installed app | Maintain association across packaging changes |
| Loopback IP | App can listen locally and provider accepts variable ports | Manage listener lifetime and port allocation |

## Worked example

The packaged edition owns `https://login.example.test/desktop` through its verified association. A portable edition lacks that facility. Register a separate loopback client using 127.0.0.1 and /return with a temporary port. Bind only to loopback and close after completion or cancellation.

## Acceptance check

Run both against a test issuer. Confirm successful return, then deliver an unrelated transaction state. Require no new session. Save route, SDK version, PKCE method and results without the authorization code.

## Reference

[IETF RFC 8252 OAuth 2.0 for Native Apps](https://www.rfc-editor.org/rfc/rfc8252.html)
