# P20-14 · Choose Spring Boot slice or full context tests

**Suggested agent IDs** 26, 10

**Deliverable** Decision matrix for Spring Boot application testing

## Quick guidance

For Spring Boot 4.2, select a focused test slice for a specific framework boundary and a full application context for production wiring. State exactly which beans are replaced. A loaded context does not establish a successful network request.

## Decision matrix

Match Spring Boot 4.2 tests to the claimed boundary and show a wiring failure invisible to a controller slice.

| Choice | When to choose it and what to verify |
|---|---|
| Alternative A | **Slice.** Use a web slice with an explicit substitute for the service to check controller mapping, request conversion and the response. Keep unrelated infrastructure outside this test. |
| Alternative B | **Full context.** Load the application with controlled external dependencies to test configuration and bean discovery. Select an actual test server only when transport behavior is in scope. |

## Worked example

A controller slice accepts a mock inventory service, but the real service depends on a missing repository bean. The full context reveals the wiring error. Keep both tests to localize future failures.

## Acceptance check

Introduce an absent bean in an isolated fixture. Confirm the focused behavior remains testable while the wiring check fails. Restore it and verify a representative request.

## Reference

[Spring Boot application testing](https://docs.spring.io/spring-boot/reference/testing/spring-boot-applications.html)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
