# P25-15 · Resolve Windows configuration paths in a Linux .NET port

**Suggested agent IDs** 27, 48, 46

**Deliverable** Linux configuration resolution decision log and alternate launch-directory tests

## Quick guidance

Diagnose missing configuration after a Windows service moves to Linux on .NET 8. Separate path separators, literal Unix filenames, drive prefixes, base directories and access failures.

## Troubleshooting tree

When startup reports a missing settings file, capture the configured path, resolved base directory and execution identity without logging file contents. On Unix under .NET 8 a backslash may be a literal filename character. If the input follows a Windows-specific path schema, have the migration owner translate its segments. Preserve literal Unix names. Route drive-qualified inputs to an explicit deployment mapping.

## Worked example

The service reads config\\night.json when launched from its installation folder on Windows. On Linux the intended file is night.json inside config. Build the path from the configured application root and separate segments. If the resulting file exists but access fails, send the permission evidence to operations.

## Acceptance check

Launch from the installation directory and a different working directory. Require both runs to load the same fixture identifier. Stop automatic translation when a literal backslash file and a nested path both exist without a documented choice.

## Reference

[Microsoft • Unix path handling in .NET 8](https://learn.microsoft.com/en-us/dotnet/core/compatibility/core-libraries/8.0/file-path-backslash)
