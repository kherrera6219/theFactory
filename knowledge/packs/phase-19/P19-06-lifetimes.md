# P19-06 · Scope .NET dependency injection for a singleton worker with a scoped database context

Give each background job its own scope for short-lived resources. Assign disposal to the component that owns creation.

## Implementation pattern

For a long-running .NET worker with a scoped repository, inject a scope factory into the worker. Create an asynchronous scope per job, resolve the handler there and await its entire operation before disposing the scope. Allow the container to release its own dependencies.

Job A imports East while job B imports West. A singleton capturing the first repository can leak tracked state. Sharing one outer scope around the whole loop has the same lifetime problem.

## Acceptance check

Log synthetic instance IDs for two overlapping jobs. Require distinct repositories, one disposal each and no use after disposal. Cancel one job and verify the other still commits.

**Deliverable** — Lifetime map and disposal trace

## Reference

[Microsoft · Dependency injection guidelines - .NET](https://learn.microsoft.com/en-us/dotnet/core/extensions/dependency-injection-guidelines)
