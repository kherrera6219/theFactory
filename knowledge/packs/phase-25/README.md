# Phase 25 · Advanced legacy modernization

Draft for review. Examples use synthetic data and illustrative thresholds. Confirm versions, policies and operating constraints for the target deployment.

[Source register](../../../docs/knowledge/v3-sources/phase-25.csv) · [Manifest](manifest.json) · [Retrieval questions](acceptance.json)

## Review exercise

Use a read-only legacy fixture with an implied decimal, a non-ASCII name and a midpoint value. Compare P25-01 through P25-03 against the same original bytes. Preserve both outputs and resolve discrepancies before transforming additional records.

## Decisions

- [P25-01 · Map COBOL implied-decimal arithmetic to Java BigDecimal](P25-01-cobol-java-decimal.md)
- [P25-02 · Decode COBOL EBCDIC text in a C# importer](P25-02-ebcdic-csharp-import.md)
- [P25-03 · Preserve COBOL midpoint rounding in C# decimal rules](P25-03-cobol-csharp-midpoints.md)
- [P25-04 · Reproduce mainframe record collation in a Java comparator](P25-04-mainframe-java-collation.md)
- [P25-05 · Stabilize a Fortran kernel behind a C interface](P25-05-fortran-c-boundary.md)
- [P25-06 · Read sequential Fortran binary files in Python](P25-06-fortran-record-markers.md)
- [P25-07 · Qualify a NumPy replacement for a Fortran solver](P25-07-numpy-fortran-solver.md)
- [P25-08 · Preserve VB6 database Null semantics in .NET forms](P25-08-vb6-dbnull-forms.md)
- [P25-09 · Rebuild VB6 validation order in Windows Forms](P25-09-vb6-winforms-validation.md)
- [P25-10 · Port Delphi Win32 component handles to Win64](P25-10-delphi-win64-handles.md)
- [P25-11 · Preserve Delphi ANSI plugin boundaries after Unicode conversion](P25-11-delphi-ansi-plugin.md)
- [P25-12 · Translate a mainframe commit interval into Spring Batch chunks](P25-12-spring-batch-restart.md)
- [P25-13 · Map JCL return code branches to Spring Batch transitions](P25-13-jcl-spring-transitions.md)
- [P25-14 · Replace a Windows service host with Linux systemd](P25-14-dotnet-systemd-worker.md)
- [P25-15 · Resolve Windows configuration paths in a Linux .NET port](P25-15-dotnet-linux-paths.md)
- [P25-16 · Move Windows document access to a sandboxed macOS app](P25-16-macos-document-access.md)
- [P25-17 · Port VBA Currency fields to a fixed-point ledger](P25-17-vba-currency-fixed.md)
- [P25-18 · Move a desktop background export to Android scheduled work](P25-18-desktop-android-export.md)
- [P25-19 · Translate SQL Server month-boundary counts to PostgreSQL](P25-19-sql-month-boundaries.md)
- [P25-20 · Preserve Oracle empty-string business rules in PostgreSQL](P25-20-oracle-postgres-empty.md)
