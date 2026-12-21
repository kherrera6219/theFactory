# P25-08 · Preserve VB6 database Null semantics in .NET forms

**Suggested agent IDs** 65, 27, 46

**Deliverable** Nullable alias transition table with save intent and database readbacks

## Quick guidance

Preserve VB6 database Null fields in .NET by distinguishing DBNull, unbound controls, explicit clearing and empty text. Verify updates with typed database readbacks.

## Migration mapping

Capture the original form's load and save behavior for a nullable text field. Keep the database value, display text and edit intent separate. Test for DBNull with Information.IsDBNull on the bound value. Treat an absent row or uninitialized control as a loading condition. Do not infer an update from an empty textbox alone.

## Worked example

A legacy contact form displays both database Null and an empty alias as a blank. Saving an unrelated phone change leaves the alias untouched. A user clearing an existing alias writes an empty string under this fixture's rule. Selecting the separate Remove alias command sends DBNull.Value through the database parameter.

## Acceptance check

Reload each record after saving in both applications. Compare field presence in the update, database null status and string length where applicable. Simulate saving before binding finishes and ensure the operation cannot erase an existing alias.

## Reference

[Microsoft • Information.IsDBNull](https://learn.microsoft.com/en-us/dotnet/api/microsoft.visualbasic.information.isdbnull)
