# P20-07 · Own shared resources through FastAPI lifespan

**Suggested agent IDs** 14, 55

**Deliverable** Implementation pattern for FastAPI lifespan

## Quick guidance

For FastAPI 0.115 with the lifespan context manager, initialize a shared resource before yielding and release it on exit. Treat each application process as a separate owner. Make partially completed startup recoverable.

## Implementation pattern

Bind shared resources to the FastAPI application lifecycle and verify startup failure and shutdown release using counters.

| Review point | Expected behavior and failure mode |
|---|---|
| Preconditions and implementation | Create the resource under a managed context and inject an isolated fake for tests. Acquire it during app startup rather than at module import. Release earlier resources if a later dependency fails. Exercise a test client that actually enters the lifespan. |
| Counterexample | Creating the pool inside every handler duplicates work. Assuming one global pool across workers can exceed connection limits. A test that never starts the app lifecycle cannot prove cleanup. |

## Worked example

Two requests use one fake pool within one application lifespan. Starting a second application instance creates its own pool. A simulated failure while loading the second resource releases the first.

## Acceptance check

Record creation and disposal counters per application. A failed startup exposes no ready route, and successful shutdown closes each owned resource once.

## Reference

[FastAPI lifespan](https://fastapi.tiangolo.com/advanced/lifespan/)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
