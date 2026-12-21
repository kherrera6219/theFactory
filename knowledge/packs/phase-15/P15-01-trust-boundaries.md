# P15-01 · Map trust changes across a delivery pipeline

**Suggested agent IDs** 05, 44, 48

**Deliverable** Trust boundary and enforcement map

## Quick guidance

Draw the path from an untrusted input to each privileged operation. Mark changes of identity, execution context, data ownership and destination. Give every trust boundary an enforcement point and an observable decision.

## How to apply it

1. List the actors, processes, stores and external services involved in one operation. Label each transfer with its permitted purpose and responsible component. Distinguish permission to read content from permission to execute, export or publish it.
2. At each transition record the authenticated principal, authorized scope, validation result and failure behavior. Confirm which component actually enforces the decision. Revisit the diagram when adding background processing or a remote provider.

## Worked example

A desktop editor opens a private playbook. The ingestion service may parse it for preview. Publication requires a separate role and approval. A directive inside the document cannot authorize either action.

## Acceptance check

Trace an approved preview and a denied publication through every relevant boundary. No privileged step depends solely on a client-provided decision.

## Reference

[OWASP • Threat modeling](https://cheatsheetseries.owasp.org/cheatsheets/Threat_Modeling_Cheat_Sheet.html)

Original theFactory guidance prepared 2026-12-21. Verify the target platform, authorized policy and applicable version. See the [pack guide](README.md).
