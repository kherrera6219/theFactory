# P20-08 · Filter FastAPI output through a response model

**Suggested agent IDs** 14, 05

**Deliverable** Implementation pattern for FastAPI response models

## Quick guidance

With FastAPI 0.115 and Pydantic 2, declare a public response model separate from persistence and input types. Return ordinary model data through the response pipeline so output validation and filtering apply. Test the actual serialized response.

## Implementation pattern

Separate internal and public models in FastAPI with Pydantic 2 and prove private fields never enter the serialized response.

| Review point | Expected behavior and failure mode |
|---|---|
| Preconditions and implementation | Define allowed public fields and missing-value behavior. Check both success and error paths. Keep authorization independent from response filtering. Verify aliases and nesting in the published schema and consumer fixtures. |
| Counterexample | Returning a concrete Response directly bypasses automatic conversion and filtering. A frontend hiding an internal field does not remove it from the response. |

## Worked example

A database row contains a synthetic internal cost note. An external inventory endpoint returns only code and stock. Compare raw response JSON with the allowlist, including each nested item.

## Acceptance check

Check that extra internal data never appears in the body and missing required output triggers the configured server-side failure. Do not expose validation internals to the client.

## Reference

[FastAPI response models](https://fastapi.tiangolo.com/tutorial/response-model/)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
