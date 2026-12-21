# P1-11 · Plan verifiable application security requirements

**Suggested agent IDs**  05, 08, 10, 44  
**Deliverable**  Security applicability and evidence matrix

## Quick guidance

For application security planning, identify sensitive data, actors, permissions and trust boundaries. Select applicable versioned ASVS requirements for web components. Map each to an owner, test and evidence. Flag missing evidence and document exclusions.

## How to apply it

1. Inventory inputs, storage, logs, outputs and external connections. Identify which controls belong to the application and which depend on its environment. Establish applicable scope before assigning a verification level.
2. Use the original versioned requirement text to confirm applicability. Record the precise requirement identifier when verified. Keep a local project rule separately labeled if there is no direct match.
3. For protected actions define an allowed case and a denied case using synthetic data. Record expected state and evidence with sensitive values omitted. Escalate unresolved requirements and avoid broad compliance claims.

## Worked example

Local project rule SEC-01. A reviewer can see an approved report but cannot post transactions. A test verifies that a disallowed action produces no ledger change. A desktop-only build needs a separate review of local file permissions.

## Acceptance check

Each selected requirement has a source version, reviewer, expected behavior and evidence status. Missing tests remain unresolved. SEC-01 is an example local ID.

## Reference

[OWASP • ASVS 5.0.0](https://owasp.org/www-project-application-security-verification-standard/)

Original theFactory guidance, reviewed 2026-12-20. The example is fictional. See the [pack index](README.md) for review and scope.
