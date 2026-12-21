# P7-06 · Model Scala 3 outcomes with explicit cases

**Suggested agent IDs** 28

**Deliverable** Outcome model and compiler evidence

## Quick guidance

Use Scala 3 algebraic data types to represent a closed set of outcomes. Match every meaningful case explicitly. Convert Java nulls and exceptions at the boundary. Pin the Scala compiler, JVM target and compatible binary dependencies.

## How to apply it

List domain states before encoding them as an enum or sealed hierarchy. Preserve the distinction between an absent value and failed processing. Inspect exhaustivity diagnostics under the actual compiler settings. Avoid a catch-all branch that silently absorbs a newly added state.

## Worked example

A preview returns Ready, Rejected or Pending. A new Expired case should force a review of every renderer and serializer. Convert unknown external wire values into an explicit boundary error when forward compatibility requires it.

## Acceptance check

Compile a fixture with the extra case and confirm the incomplete match is reported under the selected warnings policy. Exercise the Java adapter with null and each supported result.

## References

- [Scala • Scala 3 Book](https://docs.scala-lang.org/scala3/book/introduction.html)
- [Focused reference](https://docs.scala-lang.org/scala3/book/types-adts-gadts.html)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
