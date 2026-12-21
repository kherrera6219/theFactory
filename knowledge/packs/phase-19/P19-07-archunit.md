# P19-07 · Enforce Java layer dependencies with ArchUnit

Turn a dependency rule into a test over compiled application classes. Confirm that the rule sees the intended packages.

## Acceptance criteria library

The Java reviewer imports the compiled production packages for a stock application. Require a nonempty domain package and confirm the adapter package is present before testing the dependency direction.

1. Permit an adapter to depend on a domain interface.
2. Forbid domain classes from referencing persistence adapter types. In a disposable fixture add a domain constructor parameter of type SqlStockAdapter.
3. Run the same ArchUnit rule against both fixtures. Preserve the offending class pair in the failure report.

A rule that imports only the web module can appear green while inspecting no policy classes.

## Acceptance check

Require the baseline to pass, the forbidden constructor to fail and an empty import set to fail setup. Record the test configuration and imported class count.

**Deliverable** — Layer test with a negative control

## Reference

[ArchUnit User Guide](https://www.archunit.org/userguide/html/000_Index.html)
