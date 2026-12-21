# Phase 4 · Legacy modernization and data migration

Seventeen playbooks for read-only discovery, implementation planning and independent comparison. The [manifest](manifest.json) lists the only ingestion candidates. The [search fixtures](acceptance.json) and this index are supporting files.

## Review rules

- Pod E inspects approved copies only. Record the source revision, dialect, build flags, data layout and input digest. Never run unknown binaries, register controls, submit jobs or write to a production system during discovery.
- The migration lead identifies the behavior to preserve, explicit changes and missing evidence. Assign implementation to the selected target specialist. Route any approved executable comparison through the existing isolated sandbox. Keep original and candidate outputs separate.
- Compare individual records, errors, side effects and totals. A matching total can conceal two offsetting errors. A missing baseline or unsupported runtime leaves equivalence unverified. Require independent review of differences and a rollback rehearsal before a separate cutover decision.
- The examples are synthetic. IBM references for P4-01, P4-02 and P4-07 were available through search excerpts only. Confirm the exact manuals and runtime settings before relying on them. PHP 8.0 and JDK 21 are scoped migration examples, not default deployment choices.

## Playbook index

| ID | Decision | Primary role |
|---|---|---|
| P4-01 | [Decode COBOL records before translating business rules](P4-01-cobol-layout.md) | 61 |
| P4-02 | [Recover the z/OS batch job contract](P4-02-jcl-batch.md) | 70 |
| P4-03 | [Map legacy fields to PostgreSQL without silent changes](P4-03-postgres-types.md) | 45 |
| P4-04 | [Reconcile consistent snapshots under concurrent updates](P4-04-postgres-isolation.md) | 45 |
| P4-05 | [Inventory VB6 forms and COM dependencies](P4-05-vb6-inventory.md) | 65 |
| P4-06 | [Translate legacy values into explicit C# contracts](P4-06-csharp-boundary.md) | 27 |
| P4-07 | [Preserve IBM i RPG keyed record behavior](P4-07-rpg-files.md) | 67 |
| P4-08 | [Preserve Java application behavior during refactoring](P4-08-java-contract.md) | 26 |
| P4-09 | [Move a Java 8 workload to JDK 21 in controlled steps](P4-09-jdk21.md) | 26 |
| P4-10 | [Preserve PHP array keys and missing values](P4-10-php-values.md) | 17 |
| P4-11 | [Test the PHP 7.4 to 8.0 compatibility boundary](P4-11-php8.md) | 17 |
| P4-12 | [Design Go interfaces around legacy behavior](P4-12-go-idioms.md) | 36 |
| P4-13 | [Compare a Python CLI with its Go replacement](P4-13-python-go.md) | 14 |
| P4-14 | [Preserve Fortran array layout and numerical intent](P4-14-fortran-arrays.md) | 64 |
| P4-15 | [Port Delphi forms and string boundaries](P4-15-delphi-forms.md) | 66 |
| P4-16 | [Preserve Ada constraints and exception behavior](P4-16-ada-ranges.md) | 69 |
| P4-17 | [Document x86 instruction semantics and calling boundaries](P4-17-x86-behavior.md) | 68 |

## Example migration rehearsal

Use the [Phase 1 ledger SOW](../phase-01/example-sow.md) as a requirements baseline. Treat packed input as a proposed adapter, separate from the original CSV contract.

1. Decode two synthetic packed records with the P4-01 layout. Keep identifiers 0007 and 0008 as text. Expect +125 and -125 cents respectively. Reject an additional truncated record, identifying its position.
2. Use P4-03 and P4-04 to compare the same read-only snapshot. Require two accepted records, one rejection, correct keys and signs, and zero net cents in the accepted subset. Do not publish a final report when the contract requires a clean batch.
3. Rehearse a failed batch and restart with P4-02. For an approved CLI port apply P4-13 to compare diagnostics and output files. Capture baseline revision, candidate revision, fixture digest, comparison rule, observed delta and reviewer decision for each check.

## Offline preview

From the repository root with the project Python environment active, run the following command.

```powershell
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-04 --check-acceptance knowledge/packs/phase-04/acceptance.json
```

This checks document structure and lexical retrieval. It cannot certify a port, publish drafts or prove live vector retrieval.
