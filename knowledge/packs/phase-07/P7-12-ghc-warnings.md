# P7-12 · Pin GHC language extensions and warning behavior

**Suggested agent IDs** 37

**Deliverable** Compiler profile and totality checks

## Quick guidance

Record GHC version, language edition, extensions and effective warning flags for each component. Review incomplete patterns, partial functions and lazy evaluation at I/O boundaries. Reproduce the package build with its declared dependencies and compiler constraints.

## How to apply it

Read the package definition and module pragmas together. Make relevant exhaustivity warnings visible in the pinned toolchain. Decide when warnings fail the build. Prefer total handling of ordinary empty input and force the output required by the contract during tests.

## Worked example

A parser matches only a nonempty list. Empty input can fail later when a lazy result is consumed. Add an explicit empty case and test the full rendered result rather than checking only that the outer constructor exists.

## Acceptance check

Check the empty and nonempty cases, a malformed final record and an intentionally incomplete fixture. Verify the selected compiler produces the expected warning before enforcing it.

## References

- [Haskell • GHC user guide](https://ghc.gitlab.haskell.org/ghc/doc/users_guide/)
- [Focused reference](https://ghc.gitlab.haskell.org/ghc/doc/users_guide/using-warnings.html)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
