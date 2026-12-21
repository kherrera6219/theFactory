# P20-11 · Diagnose ASP.NET Core middleware short circuits

**Suggested agent IDs** 27, 59

**Deliverable** Implementation pattern for ASP.NET Core middleware

## Quick guidance

For ASP.NET Core 10, trace request middleware in registration order and response handling in reverse order for components that continue the pipeline. A terminal handler can intentionally prevent downstream middleware from executing.

## Implementation pattern

Trace .NET 10 middleware entry and return order for a terminal branch and normal route.

| Review point | Expected behavior and failure mode |
|---|---|
| Preconditions and implementation | Record explicit and framework-added stages in the effective pipeline. Place shared observation before branches it must cover. Mark normal completion and failure separately. Verify whether the response has started before attempting to alter headers. |
| Counterexample | A shared observer registered only after a terminal branch misses that branch. Invoking the next delegate after completing a terminal response can produce a second write. |

## Worked example

Place a request timer around both a health branch and a normal route. The health branch ends immediately while the normal route continues to the endpoint. The outer timer records both outcomes.

## Acceptance check

Capture entry and return events for each route. Assert no downstream event on the terminal branch, exactly one response and expected observation of failures.

## Reference

[ASP.NET Core middleware](https://learn.microsoft.com/en-us/aspnet/core/fundamentals/middleware/?view=aspnetcore-10.0)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
