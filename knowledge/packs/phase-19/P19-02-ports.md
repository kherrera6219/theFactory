# P19-02 · Invert dependencies with inventory ports and adapters

Keep stock policy independent of file formats and storage. Let the use case own narrow interfaces and wire concrete adapters at startup.

## Reference architecture

Use a read-only nightly export. The importer owns parsing. The domain owns stock validation. Reporting owns the dated view. The application defines separate read and publish ports so a reporting client never needs publish privileges.

    CSV adapter -> ImportSnapshot -> StockPolicy
                         |
                         v
                  SnapshotPublisher port
                         ^
                         |
                  Local store adapter

Arrows from the store denote implementation. At runtime the use case calls the port. Inject a fake publisher for tests. Reject a database-aware parser because format changes would force policy tests to depend on storage. Apply SOLID by keeping parsing separate, extending via adapters and testing substitutes against the same contract.

## Acceptance check

Feed B17 containing East/A/12 through both CSV and in-memory adapters. Compare identical typed records. A malformed B18 must produce a diagnostic and zero publish calls. Confirm reporting still reads B17.

**Deliverable** — Boundary diagram and port contract

## Reference

[Microsoft · Common web application architectures - .NET](https://learn.microsoft.com/en-us/dotnet/architecture/modern-web-apps-azure/common-web-application-architectures)
