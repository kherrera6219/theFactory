# P4-06 · Translate legacy values into explicit C# contracts

**Suggested agent IDs** 27

**Deliverable** C# conversion contract and adapter tests

## Quick guidance

In a C# port, model missing, empty, invalid and valid values explicitly. Use nullable annotations for compile-time intent and validate incoming data at runtime. Pin the target framework, conversion culture, numeric precision and resource ownership.

## How to apply it

1. Match the .NET target, OS and processor architecture to the deployment plan. Place legacy COM or file access behind a narrow adapter. Keep domain logic testable without the original desktop runtime.
2. Document which source states map to null, an empty string, a tagged result or an error. Select explicit format and culture for conversions. Avoid relying on a null-forgiving assertion to establish a valid input. Dispose owned resources on success and failure.

## Worked example

Distinguish missing values from empty strings and zero at the adapter boundary. If a legacy record has no field at all, preserve that as a separate case whenever an omitted value means “leave unchanged” and an explicit empty string means “clear”.

A discount field distinguishes an empty field awaiting input, an explicit zero discount and an invalid amount. A nullable decimal alone cannot preserve all three meanings. Add a separate status and keep validation messages outside the numeric field.

## Acceptance check

Run the same fixtures under two host cultures. Expect identical outcomes under the declared source format. Confirm cancellation leaves the previous committed value intact.

## References

- [Microsoft • C# documentation](https://learn.microsoft.com/en-us/dotnet/csharp/)
- [C# • Nullable reference types](https://learn.microsoft.com/en-us/dotnet/csharp/language-reference/builtin-types/nullable-reference-types)

Original theFactory guidance prepared 2026-12-20. Use the [pack review rules](README.md) before applying it.
