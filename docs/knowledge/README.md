# Knowledge Lake playbooks

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: Maintainers, operators, and AI coding agents

[Document ID TF-08-002](../MASTER_INDEX.md#section-08)

The [V3 enterprise engineering plan](V3_BUILD_PLAN.md) adds [250 researched topics](v3-sources/README.md) in Phases 19-33. See the [500-document offline results](V3_QUALIFICATION.md) for retrieval limits and review items.

See the [V2 production engineering plan](V2_BUILD_PLAN.md), [V1 foundation plan](PLAYBOOK_BUILD_PLAN.md) and [original 96-source checklist](theFactory-Knowledge-Phases.csv). Each phase below links to the source documents used in its manifest.

Repository inventory · 2026-12-21 · 500 playbooks across 33 draft packs

**Publication status.** All counts here describe files in Git. An installation can have different bundled files, uploaded overrides or active revisions. Check the scope, owner and active revision in Mission Control under **Databases**, then run an ordinary query without a staged import ID. See the [runtime guide](../KNOWLEDGE_LAKE_AND_EMBEDDINGS.md) for the publication and recovery procedure.

The [pack directory](../../knowledge/packs/) holds the actual Markdown copies. Each manifest lists the exact files to ingest. Use this catalog to open a playbook or check its publisher. Edit the original in its pack so the documentation and importer share one copy.

See the [30 corrections and fallback checks](V3_QC_RETEST.md) and [current row-level results](V3_QC_RETEST.csv). The [initial quality review](V3_QC_REVIEW.md) and [original results](V3_QC_RESULTS.csv) remain historical evidence.

## Ingestion sources

| Pack | Source folder | Manifest | Playbooks | Status |
|---|---|---|---:|---|
| 1. Planning and acceptance | [knowledge/packs/phase-01/](../../knowledge/packs/phase-01/) | [manifest.json](../../knowledge/packs/phase-01/manifest.json) | 12 | draft_for_review |
| 2. Build reliability and recovery | [knowledge/packs/phase-02/](../../knowledge/packs/phase-02/) | [manifest.json](../../knowledge/packs/phase-02/manifest.json) | 12 | draft_for_review |
| 3. Knowledge retrieval and cost | [knowledge/packs/phase-03/](../../knowledge/packs/phase-03/) | [manifest.json](../../knowledge/packs/phase-03/manifest.json) | 8 | draft_for_review |
| 4. Legacy modernization and migration | [knowledge/packs/phase-04/](../../knowledge/packs/phase-04/) | [manifest.json](../../knowledge/packs/phase-04/manifest.json) | 17 | draft_for_review |
| 5. Enterprise engineering | [knowledge/packs/phase-05/](../../knowledge/packs/phase-05/) | [manifest.json](../../knowledge/packs/phase-05/manifest.json) | 15 | draft_for_review |
| 6. Product design and entertainment | [knowledge/packs/phase-06/](../../knowledge/packs/phase-06/) | [manifest.json](../../knowledge/packs/phase-06/manifest.json) | 19 | draft_for_review |
| 7. Additional specialist languages | [knowledge/packs/phase-07/](../../knowledge/packs/phase-07/) | [manifest.json](../../knowledge/packs/phase-07/manifest.json) | 13 | draft_for_review |
| 8. Production build diagnosis and repair | [knowledge/packs/phase-08/](../../knowledge/packs/phase-08/) | [manifest.json](../../knowledge/packs/phase-08/manifest.json) | 14 | draft_for_review |
| 9. Legacy repository discovery | [knowledge/packs/phase-09/](../../knowledge/packs/phase-09/) | [manifest.json](../../knowledge/packs/phase-09/manifest.json) | 14 | draft_for_review |
| 10. Porting and behavioral equivalence | [knowledge/packs/phase-10/](../../knowledge/packs/phase-10/) | [manifest.json](../../knowledge/packs/phase-10/manifest.json) | 14 | draft_for_review |
| 11. Data conversion and cutover | [knowledge/packs/phase-11/](../../knowledge/packs/phase-11/) | [manifest.json](../../knowledge/packs/phase-11/manifest.json) | 14 | draft_for_review |
| 12. Architecture and integration | [knowledge/packs/phase-12/](../../knowledge/packs/phase-12/) | [manifest.json](../../knowledge/packs/phase-12/manifest.json) | 14 | draft_for_review |
| 13. Test strategy and release gates | [knowledge/packs/phase-13/](../../knowledge/packs/phase-13/) | [manifest.json](../../knowledge/packs/phase-13/manifest.json) | 14 | draft_for_review |
| 14. Desktop packaging and offline operation | [knowledge/packs/phase-14/](../../knowledge/packs/phase-14/) | [manifest.json](../../knowledge/packs/phase-14/manifest.json) | 14 | draft_for_review |
| 15. Secure delivery and privacy | [knowledge/packs/phase-15/](../../knowledge/packs/phase-15/) | [manifest.json](../../knowledge/packs/phase-15/manifest.json) | 14 | draft_for_review |
| 16. Operations and service recovery | [knowledge/packs/phase-16/](../../knowledge/packs/phase-16/) | [manifest.json](../../knowledge/packs/phase-16/manifest.json) | 14 | draft_for_review |
| 17. Agent coordination and resource budgets | [knowledge/packs/phase-17/](../../knowledge/packs/phase-17/) | [manifest.json](../../knowledge/packs/phase-17/manifest.json) | 14 | draft_for_review |
| 18. Production readiness and handover | [knowledge/packs/phase-18/](../../knowledge/packs/phase-18/) | [manifest.json](../../knowledge/packs/phase-18/manifest.json) | 14 | draft_for_review |
| 19. Advanced architecture and design patterns | [knowledge/packs/phase-19/](../../knowledge/packs/phase-19/) | [manifest.json](../../knowledge/packs/phase-19/manifest.json) | 20 | draft_for_review |
| 20. Frameworks, libraries and SDKs | [knowledge/packs/phase-20/](../../knowledge/packs/phase-20/) | [manifest.json](../../knowledge/packs/phase-20/manifest.json) | 25 | draft_for_review |
| 21. Database engineering and optimization | [knowledge/packs/phase-21/](../../knowledge/packs/phase-21/) | [manifest.json](../../knowledge/packs/phase-21/manifest.json) | 20 | draft_for_review |
| 22. Enterprise application development | [knowledge/packs/phase-22/](../../knowledge/packs/phase-22/) | [manifest.json](../../knowledge/packs/phase-22/manifest.json) | 20 | draft_for_review |
| 23. Advanced cybersecurity and cryptography | [knowledge/packs/phase-23/](../../knowledge/packs/phase-23/) | [manifest.json](../../knowledge/packs/phase-23/manifest.json) | 20 | draft_for_review |
| 24. Government and regulated software engineering | [knowledge/packs/phase-24/](../../knowledge/packs/phase-24/) | [manifest.json](../../knowledge/packs/phase-24/manifest.json) | 20 | draft_for_review |
| 25. Advanced legacy modernization | [knowledge/packs/phase-25/](../../knowledge/packs/phase-25/) | [manifest.json](../../knowledge/packs/phase-25/manifest.json) | 20 | draft_for_review |
| 26. Cloud, infrastructure and networking | [knowledge/packs/phase-26/](../../knowledge/packs/phase-26/) | [manifest.json](../../knowledge/packs/phase-26/manifest.json) | 15 | draft_for_review |
| 27. Advanced UI/UX and graphic design | [knowledge/packs/phase-27/](../../knowledge/packs/phase-27/) | [manifest.json](../../knowledge/packs/phase-27/manifest.json) | 15 | draft_for_review |
| 28. Advanced game development | [knowledge/packs/phase-28/](../../knowledge/packs/phase-28/) | [manifest.json](../../knowledge/packs/phase-28/manifest.json) | 20 | draft_for_review |
| 29. Mobile application development | [knowledge/packs/phase-29/](../../knowledge/packs/phase-29/) | [manifest.json](../../knowledge/packs/phase-29/manifest.json) | 10 | draft_for_review |
| 30. Performance and scalability | [knowledge/packs/phase-30/](../../knowledge/packs/phase-30/) | [manifest.json](../../knowledge/packs/phase-30/manifest.json) | 15 | draft_for_review |
| 31. Advanced AI agent orchestration | [knowledge/packs/phase-31/](../../knowledge/packs/phase-31/) | [manifest.json](../../knowledge/packs/phase-31/manifest.json) | 10 | draft_for_review |
| 32. Product management and business analysis | [knowledge/packs/phase-32/](../../knowledge/packs/phase-32/) | [manifest.json](../../knowledge/packs/phase-32/manifest.json) | 10 | draft_for_review |
| 33. Enterprise software documentation | [knowledge/packs/phase-33/](../../knowledge/packs/phase-33/) | [manifest.json](../../knowledge/packs/phase-33/manifest.json) | 10 | draft_for_review |

## How to use these copies

Run from the repository root with the project Python environment. The preview command checks a pack offline. It does not publish it.

```powershell
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-01 --check-acceptance knowledge/ingestion-acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-02
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-03
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-04 --check-acceptance knowledge/packs/phase-04/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-05 --check-acceptance knowledge/packs/phase-05/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-06 --check-acceptance knowledge/packs/phase-06/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-07 --check-acceptance knowledge/packs/phase-07/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-08 --check-acceptance knowledge/packs/phase-08/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-09 --check-acceptance knowledge/packs/phase-09/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-10 --check-acceptance knowledge/packs/phase-10/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-11 --check-acceptance knowledge/packs/phase-11/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-12 --check-acceptance knowledge/packs/phase-12/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-13 --check-acceptance knowledge/packs/phase-13/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-14 --check-acceptance knowledge/packs/phase-14/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-15 --check-acceptance knowledge/packs/phase-15/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-16 --check-acceptance knowledge/packs/phase-16/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-17 --check-acceptance knowledge/packs/phase-17/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-18 --check-acceptance knowledge/packs/phase-18/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-19 --check-acceptance knowledge/packs/phase-19/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-20 --check-acceptance knowledge/packs/phase-20/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-21 --check-acceptance knowledge/packs/phase-21/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-22 --check-acceptance knowledge/packs/phase-22/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-23 --check-acceptance knowledge/packs/phase-23/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-24 --check-acceptance knowledge/packs/phase-24/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-25 --check-acceptance knowledge/packs/phase-25/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-26 --check-acceptance knowledge/packs/phase-26/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-27 --check-acceptance knowledge/packs/phase-27/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-28 --check-acceptance knowledge/packs/phase-28/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-29 --check-acceptance knowledge/packs/phase-29/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-30 --check-acceptance knowledge/packs/phase-30/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-31 --check-acceptance knowledge/packs/phase-31/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-32 --check-acceptance knowledge/packs/phase-32/acceptance.json
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-33 --check-acceptance knowledge/packs/phase-33/acceptance.json
```

1. Select a pack folder above. Resolve each manifest file relative to that folder. Use the local Markdown body for ingestion. Publisher links are for reference checks. Do not import this catalog, unlisted guides or test fixtures as playbooks.
2. Review the preview and applicable versions before approval. Keep drafts separate from published knowledge. For P4-01, P4-02 and P4-07, verify the full IBM manuals before approving dialect-specific claims.
3. For a release, record the Git commit, pack version, approved digest and publication receipt. Compare the active revision and verify retrieval through the authorized application. See the [ingestion design](../../knowledge/INGESTION_DESIGN.md) and [runtime guide](../KNOWLEDGE_LAKE_AND_EMBEDDINGS.md).
4. For recovery, check out the recorded release in a separate workspace and compare preview digests before restoring approved material. These files cover curated playbooks only. They do not back up live mission lessons, private data, index contents or approvals.

When adding a pack, update the table and links in this catalog and rerun the previews. Keep stable IDs across updates.

## Phase 1 · Planning and acceptance

[Pack guide](../../knowledge/packs/phase-01/README.md) · Version 1.0.1 · Review due 2027-03-20

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P1-01 | [Define the problem before approving a build](../../knowledge/packs/phase-01/P1-01-discovery.md) | 01, 02 | [GOV.UK • Discovery](<https://www.gov.uk/service-manual/agile-delivery/how-the-discovery-phase-works>) |
| P1-02 | [Write a user story that can be demonstrated](../../knowledge/packs/phase-01/P1-02-stories.md) | 01, 42, 10 | [GOV.UK • Writing user stories](<https://www.gov.uk/service-manual/agile-delivery/writing-user-stories>) |
| P1-03 | [Define evidence for success](../../knowledge/packs/phase-01/P1-03-metrics.md) | 01, 02, 04, 41 | [GOV.UK • Performance metrics](<https://www.gov.uk/service-manual/measuring-success/how-to-set-performance-metrics-for-your-service>) |
| P1-04 | [Turn criteria into executable examples](../../knowledge/packs/phase-01/P1-04-scenarios.md) | 01, 10, 40, 41 | [Cucumber • Gherkin reference](<https://cucumber.io/docs/gherkin/reference/>) |
| P1-05 | [Order milestones by value and dependency](../../knowledge/packs/phase-01/P1-05-roadmap.md) | 01, 02, 44 | [GOV.UK • Developing a roadmap](<https://www.gov.uk/service-manual/agile-delivery/developing-a-roadmap>) |
| P1-06 | [Map the user journey and recovery paths](../../knowledge/packs/phase-01/P1-06-journey.md) | 01, 42, 52 | [GOV.UK • Creating an experience map](<https://www.gov.uk/service-manual/user-research/creating-an-experience-map>) |
| P1-07 | [Define system boundaries and interface ownership](../../knowledge/packs/phase-01/P1-07-boundaries.md) | 02, 44, 59 | [C4 model](<https://c4model.com/>) |
| P1-08 | [Record consequential design decisions](../../knowledge/packs/phase-01/P1-08-decisions.md) | 02, 44, 51 | [MADR • Architectural decision records](<https://adr.github.io/madr/>) |
| P1-09 | [Review changes against the approved requirements](../../knowledge/packs/phase-01/P1-09-review.md) | 12, 13, 18, 19, 24, 25, 30, 31, 50, 62 | [Google • What to look for in a code review](<https://google.github.io/eng-practices/review/reviewer/looking-for.html>) |
| P1-10 | [Split implementation into reviewable changes](../../knowledge/packs/phase-01/P1-10-slicing.md) | 12, 18, 24, 30, 44, 50, 61 | [Google • Small CLs](<https://google.github.io/eng-practices/review/developer/small-cls.html>) |
| P1-11 | [Plan verifiable application security requirements](../../knowledge/packs/phase-01/P1-11-security.md) | 05, 08, 10, 44 | [OWASP • ASVS 5.0.0](<https://owasp.org/www-project-application-security-verification-standard/>) |
| P1-12 | [Specify accessible interactions and evidence](../../knowledge/packs/phase-01/P1-12-accessibility.md) | 01, 42, 52, 10 | [W3C • WCAG 2.2](<https://www.w3.org/TR/WCAG22/>) |

## Phase 2 · Build reliability and recovery

[Pack guide](../../knowledge/packs/phase-02/README.md) · Version 1.0.0 · Review due 2027-03-20

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P2-01 | [Check the offline dependency set](../../knowledge/packs/phase-02/P2-01-npm-preflight.md) | 39, 41, 15 | [npm v11 • npm ci](<https://docs.npmjs.com/cli/v11/commands/npm-ci/>) |
| P2-02 | [Build referenced TypeScript projects in dependency order](../../knowledge/packs/phase-02/P2-02-project-build.md) | 15, 41 | [TypeScript • Project references](<https://www.typescriptlang.org/docs/handbook/project-references.html>) |
| P2-03 | [Protect public TypeScript contracts](../../knowledge/packs/phase-02/P2-03-typescript-contracts.md) | 15, 41 | [TypeScript • Handbook](<https://www.typescriptlang.org/docs/handbook/intro.html>) |
| P2-04 | [Prevent stale JavaScript responses from changing state](../../knowledge/packs/phase-02/P2-04-async-state.md) | 15, 10 | [MDN • JavaScript Guide](<https://developer.mozilla.org/en-US/docs/Web/JavaScript/Guide>) |
| P2-05 | [Verify Phaser startup and scene restarts](../../knowledge/packs/phase-02/P2-05-phaser-scenes.md) | 15, 57, 39, 41 | [Phaser • API reference](<https://docs.phaser.io/>) |
| P2-06 | [Verify the Vite production bundle at its real destination](../../knowledge/packs/phase-02/P2-06-vite-bundle.md) | 15, 48, 11, 41 | [Vite • Building for production](<https://vite.dev/guide/build.html>) |
| P2-07 | [Test a complete user journey in Playwright](../../knowledge/packs/phase-02/P2-07-playwright-journeys.md) | 10, 41, 15 | [Playwright • Best practices](<https://playwright.dev/docs/best-practices>) |
| P2-08 | [Review Electron renderer and main-process boundaries](../../knowledge/packs/phase-02/P2-08-electron-boundaries.md) | 48, 15, 05 | [Electron • Security recommendations](<https://www.electronjs.org/docs/latest/tutorial/security>) |
| P2-09 | [Build a reproducible runtime image](../../knowledge/packs/phase-02/P2-09-docker-build.md) | 11, 48, 39 | [Docker • Build best practices](<https://docs.docker.com/build/building/best-practices/>) |
| P2-10 | [Preserve exact Python ledger values](../../knowledge/packs/phase-02/P2-10-python-ledger.md) | 14, 10, 47 | [Python • Standard library](<https://docs.python.org/3/library/>) |
| P2-11 | [Retain minimal regression examples with Hypothesis](../../knowledge/packs/phase-02/P2-11-hypothesis-properties.md) | 10, 40, 14 | [Hypothesis • Documentation](<https://hypothesis.readthedocs.io/en/latest/>) |
| P2-12 | [Separate input validation from authorization](../../knowledge/packs/phase-02/P2-12-validation-policy.md) | 05, 44, 10 | [OWASP • Cheat Sheet Series](<https://cheatsheetseries.owasp.org/>) |

## Phase 3 · Knowledge retrieval and cost

[Pack guide](../../knowledge/packs/phase-03/README.md) · Version 1.0.0 · Review due 2027-03-20

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P3-01 | [Verify a Qdrant write end to end](../../knowledge/packs/phase-03/P3-01-qdrant-points.md) | 06, 44 | [Qdrant • Points](<https://qdrant.tech/documentation/concepts/points/>) |
| P3-02 | [Trace a playbook to its sources and reviewer](../../knowledge/packs/phase-03/P3-02-provenance.md) | 06, 51 | [W3C • PROV overview](<https://www.w3.org/TR/prov-overview/>) |
| P3-03 | [Evaluate Milvus retrieval against known questions](../../knowledge/packs/phase-03/P3-03-milvus-ranking.md) | 06, 60 | [Milvus • Multi-vector hybrid search](<https://milvus.io/docs/multi-vector-search.md>) |
| P3-04 | [Verify Gemini cache usage across mission slices](../../knowledge/packs/phase-03/P3-04-gemini-cache.md) | 03, 04, 06 | [Google • Gemini context caching](<https://ai.google.dev/gemini-api/docs/caching>) |
| P3-05 | [Measure where mission time and spend go](../../knowledge/packs/phase-03/P3-05-telemetry.md) | 55, 49, 04 | [OpenTelemetry • Signals](<https://opentelemetry.io/docs/concepts/signals/>) |
| P3-06 | [Retrieve prior decisions within project boundaries](../../knowledge/packs/phase-03/P3-06-neo4j-projects.md) | 06, 46 | [Neo4j • Cypher patterns](<https://neo4j.com/docs/cypher-manual/current/patterns/>) |
| P3-07 | [Measure OpenAI prompt reuse without double counting](../../knowledge/packs/phase-03/P3-07-openai-cache.md) | 03, 04, 06 | [OpenAI • Prompt caching](<https://platform.openai.com/docs/guides/prompt-caching>) |
| P3-08 | [Reconcile Claude cache reads, writes and plain input](../../knowledge/packs/phase-03/P3-08-claude-cache.md) | 03, 04, 06 | [Anthropic • Prompt caching](<https://platform.claude.com/docs/en/build-with-claude/prompt-caching>) |

## Phase 4 · Legacy modernization and migration

[Pack guide](../../knowledge/packs/phase-04/README.md) · Version 1.0.1 · Review due 2027-03-20

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P4-01 | [Decode COBOL records before translating business rules](../../knowledge/packs/phase-04/P4-01-cobol-layout.md) | 61, 63, 47 | [IBM Enterprise COBOL for z/OS V5.2 Programming Guide](<https://publibfp.dhe.ibm.com/epubs/pdf/igy5pg20.pdf>) |
| P4-02 | [Recover the z/OS batch job contract](../../knowledge/packs/phase-04/P4-02-jcl-batch.md) | 70, 47, 55 | [IBM Redbooks - ABCs of z/OS System Programming, Volume 1](<https://www.redbooks.ibm.com/redbooks/pdfs/sg246981.pdf>) |
| P4-03 | [Map legacy fields to PostgreSQL without silent changes](../../knowledge/packs/phase-04/P4-03-postgres-types.md) | 45, 47 | [PostgreSQL • Data types](<https://www.postgresql.org/docs/current/datatype.html>) |
| P4-04 | [Reconcile consistent snapshots under concurrent updates](../../knowledge/packs/phase-04/P4-04-postgres-isolation.md) | 45, 47, 10 | [PostgreSQL • Transaction isolation](<https://www.postgresql.org/docs/current/transaction-iso.html>) |
| P4-05 | [Inventory VB6 forms and COM dependencies](../../knowledge/packs/phase-04/P4-05-vb6-inventory.md) | 65, 46, 48 | [Microsoft • VB6 support statement](<https://learn.microsoft.com/en-us/previous-versions/visualstudio/visual-basic-6/visual-basic-6-support-policy>) |
| P4-06 | [Translate legacy values into explicit C# contracts](../../knowledge/packs/phase-04/P4-06-csharp-boundary.md) | 27 | [Microsoft • C# documentation](<https://learn.microsoft.com/en-us/dotnet/csharp/>) |
| P4-07 | [Preserve IBM i RPG keyed record behavior](../../knowledge/packs/phase-04/P4-07-rpg-files.md) | 67, 47 | [IBM developerWorks - Decoupling RPG database IO using Rational Open Access](<https://www.ibm.com/support/pages/system/files/inline-files/i-roaforsql-pdf.pdf>) |
| P4-08 | [Preserve Java application behavior during refactoring](../../knowledge/packs/phase-04/P4-08-java-contract.md) | 26 | [Java • Dev.java Learn](<https://dev.java/learn/>) |
| P4-09 | [Move a Java 8 workload to JDK 21 in controlled steps](../../knowledge/packs/phase-04/P4-09-jdk21.md) | 26, 46 | [Oracle • JDK 21 Migration Guide](<https://docs.oracle.com/en/java/javase/21/migrate/>) |
| P4-10 | [Preserve PHP array keys and missing values](../../knowledge/packs/phase-04/P4-10-php-values.md) | 17 | [PHP • Manual](<https://www.php.net/manual/en/>) |
| P4-11 | [Test the PHP 7.4 to 8.0 compatibility boundary](../../knowledge/packs/phase-04/P4-11-php8.md) | 17, 46 | [PHP • Migrating from 7.4 to 8.0](<https://www.php.net/manual/en/migration80.php>) |
| P4-12 | [Design Go interfaces around legacy behavior](../../knowledge/packs/phase-04/P4-12-go-idioms.md) | 36 | [Go • Effective Go](<https://go.dev/doc/effective_go>) |
| P4-13 | [Compare a Python CLI with its Go replacement](../../knowledge/packs/phase-04/P4-13-python-go.md) | 14, 36, 46 | [Go • Testing](<https://pkg.go.dev/testing>) |
| P4-14 | [Preserve Fortran array layout and numerical intent](../../knowledge/packs/phase-04/P4-14-fortran-arrays.md) | 64, 46 | [Fortran-lang • Quickstart](<https://fortran-lang.org/learn/quickstart/>) |
| P4-15 | [Port Delphi forms and string boundaries](../../knowledge/packs/phase-04/P4-15-delphi-forms.md) | 66, 46 | [Embarcadero • Delphi language guide](<https://docwiki.embarcadero.com/RADStudio/Athens/en/Delphi_Language_Guide_Index>) |
| P4-16 | [Preserve Ada constraints and exception behavior](../../knowledge/packs/phase-04/P4-16-ada-ranges.md) | 69, 46 | [Ada • Reference Manual](<https://www.adaic.org/resources/add_content/standards/22rm/html/RM-TTL.html>) |
| P4-17 | [Document x86 instruction semantics and calling boundaries](../../knowledge/packs/phase-04/P4-17-x86-behavior.md) | 68, 09 | [Intel • Architecture manuals](<https://www.intel.com/content/www/us/en/developer/articles/technical/intel-sdm.html>) |

## Phase 5 · Enterprise engineering

[Pack guide](../../knowledge/packs/phase-05/README.md) · Version 1.0.0 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P5-01 | [Assign secure development responsibilities before release](../../knowledge/packs/phase-05/P5-01-ssdf-release.md) | 05, 08, 11 | [NIST • SSDF SP 800-218](<https://csrc.nist.gov/pubs/sp/800/218/final>) |
| P5-02 | [Map personal data from collection through deletion](../../knowledge/packs/phase-05/P5-02-privacy-flows.md) | 56, 01, 08 | [NIST • Privacy Framework](<https://www.nist.gov/privacy-framework>) |
| P5-03 | [Review authentication assurance and account recovery](../../knowledge/packs/phase-05/P5-03-identity-recovery.md) | 05, 08 | [NIST • SP 800-63B-4](<https://pages.nist.gov/800-63-4/sp800-63b.html>) |
| P5-04 | [Plan key rotation without losing archived data](../../knowledge/packs/phase-05/P5-04-key-lifecycle.md) | 05, 08, 11 | [NIST • SP 800-57 Part 1 Rev. 5](<https://csrc.nist.gov/pubs/sp/800/57/pt1/r5/final>) |
| P5-05 | [Freeze a versioned OpenAPI contract for parallel work](../../knowledge/packs/phase-05/P5-05-openapi-contract.md) | 44, 59, 10 | [OpenAPI Specification](<https://spec.openapis.org/oas/latest.html>) |
| P5-06 | [Keep HTTP problem details useful and safe](../../knowledge/packs/phase-05/P5-06-problem-details.md) | 44, 59, 10 | [IETF • RFC 9457](<https://www.rfc-editor.org/rfc/rfc9457.html>) |
| P5-07 | [Handle ambiguous HTTP outcomes without duplicate writes](../../knowledge/packs/phase-05/P5-07-http-retries.md) | 54, 59, 10 | [IETF • RFC 9110](<https://www.rfc-editor.org/rfc/rfc9110.html>) |
| P5-08 | [Reconcile SPDX license declarations with shipped components](../../knowledge/packs/phase-05/P5-08-spdx-licenses.md) | 08, 39, 07 | [SPDX • License List](<https://spdx.org/licenses/>) |
| P5-09 | [Bind a CycloneDX SBOM to the delivered artifact](../../knowledge/packs/phase-05/P5-09-cyclonedx-sbom.md) | 08, 39, 11 | [CycloneDX • Specification](<https://cyclonedx.org/specification/overview/>) |
| P5-10 | [Verify build provenance before claiming a SLSA level](../../knowledge/packs/phase-05/P5-10-slsa-evidence.md) | 07, 11, 08 | [SLSA • Supply chain levels](<https://slsa.dev/spec/v1.1/levels>) |
| P5-11 | [Define a measurable service objective and recovery drill](../../knowledge/packs/phase-05/P5-11-sre-objectives.md) | 55, 02, 11 | [Google • SRE Workbook](<https://sre.google/workbook/table-of-contents/>) |
| P5-12 | [Organize documentation by the reader’s task](../../knowledge/packs/phase-05/P5-12-diataxis-docs.md) | 51, 01 | [Diátaxis](<https://diataxis.fr/>) |
| P5-13 | [Classify release changes against the public API](../../knowledge/packs/phase-05/P5-13-semantic-versioning.md) | 07, 11 | [Semantic Versioning](<https://semver.org/>) |
| P5-14 | [Write a changelog operators can act on](../../knowledge/packs/phase-05/P5-14-release-notes.md) | 07, 51 | [Keep a Changelog](<https://keepachangelog.com/en/1.1.0/>) |
| P5-15 | [Gate AI-assisted changes on observable outcomes](../../knowledge/packs/phase-05/P5-15-ai-risk.md) | 06, 08, 60 | [NIST • AI Risk Management Framework](<https://www.nist.gov/itl/ai-risk-management-framework>) |

## Phase 6 · Product design and entertainment

[Pack guide](../../knowledge/packs/phase-06/README.md) · Version 1.0.1 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P6-01 | [Choose a prototype for one unanswered question](../../knowledge/packs/phase-06/P6-01-prototype.md) | 42, 52, 01 | [GOV.UK • Prototyping](<https://www.gov.uk/service-manual/design/making-prototypes>) |
| P6-02 | [Make keyboard focus predictable through a modal dialog](../../knowledge/packs/phase-06/P6-02-dialog-focus.md) | 42, 52 | [WAI • ARIA Authoring Practices](<https://www.w3.org/WAI/ARIA/apg/>) |
| P6-03 | [Define reusable visual roles and component states](../../knowledge/packs/phase-06/P6-03-design-tokens.md) | 42, 51 | [US Web Design System • Design tokens](<https://designsystem.digital.gov/design-tokens/>) |
| P6-04 | [Keep Windows commands usable when the window shrinks](../../knowledge/packs/phase-06/P6-04-fluent-layout.md) | 42, 48 | [Microsoft • Fluent 2](<https://fluent2.microsoft.design/>) |
| P6-05 | [Measure loading, interaction and layout stability](../../knowledge/packs/phase-06/P6-05-web-vitals.md) | 09, 49, 42 | [web.dev • Web Vitals](<https://web.dev/articles/vitals>) |
| P6-06 | [Exercise bidirectional text and translated layouts](../../knowledge/packs/phase-06/P6-06-localization.md) | 42, 53 | [W3C • Internationalization quick tips](<https://www.w3.org/International/quicktips/>) |
| P6-07 | [Turn a game rule into a playtest hypothesis](../../knowledge/packs/phase-06/P6-07-mda.md) | 57, 01, 42 | [MDA • Mechanics, Dynamics, Aesthetics](<https://users.cs.northwestern.edu/~hunicke/MDA.pdf>) |
| P6-08 | [Keep simulation independent of rendering speed](../../knowledge/packs/phase-06/P6-08-game-clock.md) | 15, 57, 49 | [MDN • Anatomy of a video game](<https://developer.mozilla.org/en-US/docs/Games/Anatomy>) |
| P6-09 | [Use one coordinate convention for movement and selection](../../knowledge/packs/phase-06/P6-09-hex-grid.md) | 57, 42, 10 | [Red Blob Games • Hexagonal grids](<https://www.redblobgames.com/grids/hexagons/>) |
| P6-10 | [Prevent seams and inconsistent mountain lighting](../../knowledge/packs/phase-06/P6-10-terrain-art.md) | 57, 42 | [Tiled • Terrain sets](<https://doc.mapeditor.org/en/stable/manual/terrain/>) |
| P6-11 | [Communicate combat outcomes through multiple channels](../../knowledge/packs/phase-06/P6-11-accessible-combat.md) | 52, 57, 43 | [Xbox Accessibility Guidelines](<https://learn.microsoft.com/en-us/gaming/accessibility/guidelines>) |
| P6-12 | [Manage Web Audio across restarts and backgrounding](../../knowledge/packs/phase-06/P6-12-audio-lifecycle.md) | 43, 15 | [MDN • Web Audio best practices](<https://developer.mozilla.org/en-US/docs/Web/API/Web_Audio_API/Best_practices>) |
| P6-13 | [Separate problem discovery from choosing a solution](../../knowledge/packs/phase-06/P6-13-double-diamond.md) | 01, 42 | [Design Council • Double Diamond](<https://www.designcouncil.org.uk/our-resources/the-double-diamond/>) |
| P6-14 | [Turn a product goal into a reviewable increment](../../knowledge/packs/phase-06/P6-14-product-goal.md) | 01, 02, 10 | [Scrum Guide](<https://scrumguides.org/scrum-guide.html>) |
| P6-15 | [Adapt navigation to Apple device and window contexts](../../knowledge/packs/phase-06/P6-15-apple-navigation.md) | 42, 58 | [Apple • Human Interface Guidelines](<https://developer.apple.com/design/human-interface-guidelines/>) |
| P6-16 | [Map Material components to semantic color and type roles](../../knowledge/packs/phase-06/P6-16-material-roles.md) | 42, 58 | [Android Developers - Material Design 3 in Compose](<https://developer.android.com/develop/ui/compose/designsystems/material3>) |
| P6-17 | [Assign Godot match state and scene ownership](../../knowledge/packs/phase-06/P6-17-godot-scenes.md) | 57, 44, 49 | [Godot • Scene organization](<https://docs.godotengine.org/en/stable/tutorials/best_practices/scene_organization.html>) |
| P6-18 | [Keep Godot terrain visuals and collision aligned](../../knowledge/packs/phase-06/P6-18-godot-layers.md) | 57, 42 | [Godot • Using TileMaps](<https://docs.godotengine.org/en/stable/tutorials/2d/using_tilemaps.html>) |
| P6-19 | [Qualify a glTF asset for the target renderer](../../knowledge/packs/phase-06/P6-19-gltf-assets.md) | 42, 57, 49 | [Khronos • glTF](<https://www.khronos.org/gltf/>) |

## Phase 7 · Additional specialist languages

[Pack guide](../../knowledge/packs/phase-07/README.md) · Version 1.0.1 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P7-01 | [Validate C integer conversions and object lifetime](../../knowledge/packs/phase-07/P7-01-c-conversions.md) | 20, 19 | [C • cppreference](<https://en.cppreference.com/w/c.html>) |
| P7-02 | [Make C++ resource ownership visible in interfaces](../../knowledge/packs/phase-07/P7-02-cpp-raii.md) | 21, 19 | [C++ Core Guidelines](<https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines>) |
| P7-03 | [Design Rust ownership and recoverable errors](../../knowledge/packs/phase-07/P7-03-rust-result.md) | 22 | [Rust • The Rust Book](<https://doc.rust-lang.org/book/>) |
| P7-04 | [Keep Ruby text decoding and I/O failures explicit](../../knowledge/packs/phase-07/P7-04-ruby-encoding.md) | 16 | [Ruby • API docs](<https://docs.ruby-lang.org/en/>) |
| P7-05 | [Control Kotlin nullability and coroutine lifetimes](../../knowledge/packs/phase-07/P7-05-kotlin-coroutines.md) | 29 | [Android Developers - Best practices for coroutines](<https://developer.android.com/kotlin/coroutines/coroutines-best-practices>) |
| P7-06 | [Model Scala 3 outcomes with explicit cases](../../knowledge/packs/phase-07/P7-06-scala-types.md) | 28 | [Scala • Scala 3 Book](<https://docs.scala-lang.org/scala3/book/introduction.html>) |
| P7-07 | [Match Zig allocation and cleanup to the pinned release](../../knowledge/packs/phase-07/P7-07-zig-allocators.md) | 23 | [Zig • Language reference](<https://ziglang.org/documentation/>) |
| P7-08 | [Detect silent vector recycling and missingness in R](../../knowledge/packs/phase-07/P7-08-r-recycling.md) | 33 | [R Project • Manuals](<https://cran.r-project.org/manuals.html>) |
| P7-09 | [Check MATLAB shape and precision before arithmetic](../../knowledge/packs/phase-07/P7-09-matlab-shapes.md) | 32 | [MathWorks • MATLAB](<https://www.mathworks.com/help/matlab/>) |
| P7-10 | [Verify Julia dispatch and array axes in a pinned environment](../../knowledge/packs/phase-07/P7-10-julia-dispatch.md) | 34 | [Julia • Manual](<https://docs.julialang.org/en/v1/>) |
| P7-11 | [Preserve Wolfram evaluation order and exact arithmetic](../../knowledge/packs/phase-07/P7-11-wolfram-rules.md) | 35 | [Wolfram Language • Documentation](<https://reference.wolfram.com/language/>) |
| P7-12 | [Pin GHC language extensions and warning behavior](../../knowledge/packs/phase-07/P7-12-ghc-warnings.md) | 37 | [Haskell • GHC user guide](<https://ghc.gitlab.haskell.org/ghc/doc/users_guide/>) |
| P7-13 | [Protect OCaml module boundaries with variant tests](../../knowledge/packs/phase-07/P7-13-ocaml-modules.md) | 38 | [OCaml • Documentation](<https://ocaml.org/docs>) |

## Phase 8 · Production build diagnosis and repair

[Pack guide](../../knowledge/packs/phase-08/README.md) · Version 1.0.1 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P8-01 | [Diagnose TS2307 for an installed TypeScript dependency](../../knowledge/packs/phase-08/P8-01-ts-resolution.md) | 15, 39, 41 | [TypeScript • traceResolution](<https://www.typescriptlang.org/tsconfig/traceResolution.html>) |
| P8-02 | [Resolve a Node package that exists but cannot load](../../knowledge/packs/phase-08/P8-02-node-exports.md) | 15, 39, 48 | [Node.js • Packages](<https://nodejs.org/api/packages.html>) |
| P8-03 | [Find why two dependency versions are installed](../../knowledge/packs/phase-08/P8-03-npm-explain.md) | 39, 15, 08 | [npm v11 • npm explain](<https://docs.npmjs.com/cli/v11/commands/npm-explain/>) |
| P8-04 | [Check what an npm package actually ships](../../knowledge/packs/phase-08/P8-04-npm-artifact.md) | 11, 15, 39 | [npm v11 • npm pack](<https://docs.npmjs.com/cli/v11/commands/npm-pack/>) |
| P8-05 | [Catch Windows-to-Linux filename case drift](../../knowledge/packs/phase-08/P8-05-path-case.md) | 15, 48, 41 | [TypeScript • forceConsistentCasingInFileNames](<https://www.typescriptlang.org/tsconfig/forceConsistentCasingInFileNames.html>) |
| P8-06 | [Prevent stale emitted files from passing a failed build](../../knowledge/packs/phase-08/P8-06-stale-output.md) | 15, 41, 11 | [TypeScript • noEmitOnError](<https://www.typescriptlang.org/tsconfig/noEmitOnError.html>) |
| P8-07 | [Recover useful files from an incomplete generation](../../knowledge/packs/phase-08/P8-07-response-inventory.md) | 41, 12, 50, 10 | [JSON Schema • Object](<https://json-schema.org/understanding-json-schema/reference/object>) |
| P8-08 | [Retain measurable repair progress without shipping a broken build](../../knowledge/packs/phase-08/P8-08-repair-diff.md) | 41, 07, 50 | [Git • git diff](<https://git-scm.com/docs/git-diff>) |
| P8-09 | [Isolate parallel repairs and reconcile their changes](../../knowledge/packs/phase-08/P8-09-parallel-worktrees.md) | 07, 12, 44, 41 | [Git • git worktree](<https://git-scm.com/docs/git-worktree>) |
| P8-10 | [Find the earliest reproducible regression](../../knowledge/packs/phase-08/P8-10-bisect-regression.md) | 07, 10, 41 | [Git • git bisect](<https://git-scm.com/docs/git-bisect>) |
| P8-11 | [Stop repeated paid repair attempts on mission resume](../../knowledge/packs/phase-08/P8-11-retry-budget.md) | 03, 04, 41 | [Google SRE • Addressing cascading failures](<https://sre.google/sre-book/addressing-cascading-failures/>) |
| P8-12 | [Detect missing tests before treating a suite as green](../../knowledge/packs/phase-08/P8-12-pytest-collection.md) | 10, 14, 41 | [pytest • Invocation and usage](<https://docs.pytest.org/en/stable/how-to/usage.html>) |
| P8-13 | [Report flaky browser tests without hiding the first failure](../../knowledge/packs/phase-08/P8-13-browser-retries.md) | 10, 41, 49 | [Playwright • Retries](<https://playwright.dev/docs/test-retries>) |
| P8-14 | [Compare two builds before claiming reproducibility](../../knowledge/packs/phase-08/P8-14-build-parity.md) | 11, 07, 60 | [Debian Policy Manual - Reproducibility, section 4.15](<https://www.debian.org/doc/debian-policy/ch-source.html#reproducibility>) |

## Phase 9 · Legacy repository discovery

[Pack guide](../../knowledge/packs/phase-09/README.md) · Version 1.0.1 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P9-01 | [Inventory ZIP members before unpacking](../../knowledge/packs/phase-09/P9-01-zip-inventory.md) | 46, 39, 05 | [Python • zipfile](<https://docs.python.org/3/library/zipfile.html>) |
| P9-02 | [Distinguish a source archive from a release](../../knowledge/packs/phase-09/P9-02-snapshot.md) | 07, 46, 61 | [GitHub • Downloading source code archives](<https://docs.github.com/en/repositories/working-with-files/using-files/downloading-source-code-archives>) |
| P9-03 | [Resolve missing Git submodule evidence](../../knowledge/packs/phase-09/P9-03-gitlinks.md) | 07, 39, 46 | [Git • Submodules](<https://git-scm.com/docs/gitsubmodules>) |
| P9-04 | [Identify missing Git LFS assets](../../knowledge/packs/phase-09/P9-04-lfs.md) | 39, 42, 43, 46 | [GitHub • Git Large File Storage](<https://docs.github.com/en/repositories/working-with-files/managing-large-files/about-git-large-file-storage>) |
| P9-05 | [Classify mixed-language repositories by build target](../../knowledge/packs/phase-09/P9-05-language-evidence.md) | 61, 62, 46 | [GitHub Linguist • Language detection](<https://github.com/github-linguist/linguist/blob/main/docs/how-linguist-works.md>) |
| P9-06 | [Identify COBOL source form and compiler assumptions](../../knowledge/packs/phase-09/P9-06-cobol-dialect.md) | 63, 61, 46 | [GnuCOBOL • Compiler manual](<https://gnucobol.sourceforge.io/doc/gnucobol.html>) |
| P9-07 | [Recover Fortran form and build flags](../../knowledge/packs/phase-09/P9-07-fortran-flags.md) | 64, 61, 46 | [GNU Fortran • Dialect options](<https://gcc.gnu.org/onlinedocs/gfortran/Fortran-Dialect-Options.html>) |
| P9-08 | [Preserve checkout transformations and encoding evidence](../../knowledge/packs/phase-09/P9-08-git-attributes.md) | 07, 47, 46 | [Git • gitattributes](<https://git-scm.com/docs/gitattributes>) |
| P9-09 | [Locate the source of generated Protobuf clients](../../knowledge/packs/phase-09/P9-09-protobuf-inputs.md) | 44, 59, 39 | [Protocol Buffers • proto3 language guide](<https://protobuf.dev/programming-guides/proto3/>) |
| P9-10 | [Separate Maven parents from reactor modules](../../knowledge/packs/phase-09/P9-10-maven-structure.md) | 26, 39, 46 | [Apache Maven • Introduction to the POM](<https://maven.apache.org/guides/introduction/introduction-to-the-pom.html>) |
| P9-11 | [Recover inherited MSBuild configuration](../../knowledge/packs/phase-09/P9-11-msbuild-imports.md) | 27, 48, 46 | [Microsoft • Customize the build by folder](<https://learn.microsoft.com/en-us/visualstudio/msbuild/customize-by-directory>) |
| P9-12 | [Identify the complete CMake toolchain profile](../../knowledge/packs/phase-09/P9-12-cmake-presets.md) | 20, 21, 09, 48 | [CMake • Presets manual](<https://cmake.org/cmake/help/latest/manual/cmake-presets.7.html>) |
| P9-13 | [Map Python console commands and plugin entry points](../../knowledge/packs/phase-09/P9-13-python-entrypoints.md) | 14, 39, 59 | [Python Packaging • Entry points specification](<https://packaging.python.org/en/latest/specifications/entry-points/>) |
| P9-14 | [Audit missing localized resources in .NET deliveries](../../knowledge/packs/phase-09/P9-14-satellite-resources.md) | 27, 53, 48 | [.NET • Packaging and deploying resources](<https://learn.microsoft.com/en-us/dotnet/core/extensions/package-and-deploy-resources>) |

## Phase 10 · Porting and behavioral equivalence

[Pack guide](../../knowledge/packs/phase-10/README.md) · Version 1.0.1 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P10-01 | [Freeze a trustworthy golden output before porting](../../knowledge/packs/phase-10/P10-01-golden-baseline.md) | 46, 10, 41 | [Jest • Snapshot testing](<https://jestjs.io/docs/snapshot-testing>) |
| P10-02 | [Pair source and target runs by immutable case ID](../../knowledge/packs/phase-10/P10-02-case-pairs.md) | 40, 10, 46 | [pytest • Parametrization](<https://docs.pytest.org/en/stable/how-to/parametrize.html>) |
| P10-03 | [Compare filesystem side effects outside standard output](../../knowledge/packs/phase-10/P10-03-side-effects.md) | 41, 46, 10 | [pytest • Temporary paths](<https://docs.pytest.org/en/stable/how-to/tmp_path.html>) |
| P10-04 | [Compare timeouts at exact virtual clock boundaries](../../knowledge/packs/phase-10/P10-04-virtual-clock.md) | 10, 15, 46 | [Playwright • Clock](<https://playwright.dev/docs/clock>) |
| P10-05 | [Replay random choices across language runtimes](../../knowledge/packs/phase-10/P10-05-random-replay.md) | 46, 57, 40 | [Python • Pseudorandom numbers](<https://docs.python.org/3/library/random.html>) |
| P10-06 | [Compare visually identical accented names after porting](../../knowledge/packs/phase-10/P10-06-unicode-parity.md) | 53, 46, 10 | [Unicode • UAX 15](<https://www.unicode.org/reports/tr15/>) |
| P10-07 | [Compare JSON payloads without erasing contract differences](../../knowledge/packs/phase-10/P10-07-json-parity.md) | 59, 10, 46 | [IETF • RFC 8259](<https://www.rfc-editor.org/rfc/rfc8259.html>) |
| P10-08 | [Compare XML serialization with an explicit canonicalization policy](../../knowledge/packs/phase-10/P10-08-xml-parity.md) | 59, 46, 10 | [W3C • Canonical XML 1.1](<https://www.w3.org/TR/xml-c14n11/>) |
| P10-09 | [Compare logical CSV records across quoting conventions](../../knowledge/packs/phase-10/P10-09-csv-records.md) | 47, 46, 40 | [IETF • RFC 4180](<https://www.rfc-editor.org/rfc/rfc4180.html>) |
| P10-10 | [Choose an error budget for floating-point comparisons](../../knowledge/packs/phase-10/P10-10-numeric-budget.md) | 31, 46, 10 | [Python • PEP 485](<https://peps.python.org/pep-0485/>) |
| P10-11 | [Disambiguate a repeated local time when daylight saving ends](../../knowledge/packs/phase-10/P10-11-dst-fold.md) | 53, 46, 47 | [Python • PEP 495](<https://peps.python.org/pep-0495/>) |
| P10-12 | [Distinguish unordered rows from missing duplicates](../../knowledge/packs/phase-10/P10-12-stable-order.md) | 45, 46, 10 | [PostgreSQL • ORDER BY](<https://www.postgresql.org/docs/current/queries-order.html>) |
| P10-13 | [Find the first divergent state transition](../../knowledge/packs/phase-10/P10-13-state-sequences.md) | 40, 10, 46 | [Hypothesis • Stateful testing](<https://hypothesis.readthedocs.io/en/latest/stateful.html>) |
| P10-14 | [Separate intended behavior changes from unexplained drift](../../knowledge/packs/phase-10/P10-14-approved-deviation.md) | 46, 01, 60 | [MADR • Architecture decision records](<https://adr.github.io/madr/>) |

## Phase 11 · Data conversion and cutover

[Pack guide](../../knowledge/packs/phase-11/README.md) · Version 1.0.1 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P11-01 | [Preserve the distinction between blank text and missing fields](../../knowledge/packs/phase-11/P11-01-csv-nulls.md) | 47, 45, 40 | [PostgreSQL • COPY](<https://www.postgresql.org/docs/current/sql-copy.html>) |
| P11-02 | [Detect identity collisions during Unicode conversion](../../knowledge/packs/phase-11/P11-02-unicode-keys.md) | 47, 53, 45 | [Unicode • Normalization forms](<https://unicode.org/reports/tr15/>) |
| P11-03 | [Resolve repeated local times without changing event order](../../knowledge/packs/phase-11/P11-03-clock-fold.md) | 47, 14, 45 | [Python • zoneinfo](<https://docs.python.org/3/library/zoneinfo.html>) |
| P11-04 | [Reconcile parent and child keys after remapping](../../knowledge/packs/phase-11/P11-04-foreign-keys.md) | 47, 45, 10 | [PostgreSQL • Constraints](<https://www.postgresql.org/docs/current/ddl-constraints.html>) |
| P11-05 | [Resume chunked extraction at the last committed boundary](../../knowledge/packs/phase-11/P11-05-batch-cursor.md) | 47, 45, 55 | [PostgreSQL • LIMIT and OFFSET](<https://www.postgresql.org/docs/current/queries-limit.html>) |
| P11-06 | [Separate duplicate delivery from conflicting updates](../../knowledge/packs/phase-11/P11-06-replay-identity.md) | 47, 45, 59 | [PostgreSQL • INSERT and ON CONFLICT](<https://www.postgresql.org/docs/current/sql-insert.html>) |
| P11-07 | [Find duplicated records hidden by matching totals](../../knowledge/packs/phase-11/P11-07-bag-difference.md) | 47, 45, 10 | [PostgreSQL • Combining queries](<https://www.postgresql.org/docs/current/queries-union.html>) |
| P11-08 | [Compare NULL and zero with a null-aware SQL filter](../../knowledge/packs/phase-11/P11-08-nullable-diff.md) | 47, 45, 10 | [PostgreSQL • Comparison operators](<https://www.postgresql.org/docs/current/functions-comparison.html>) |
| P11-09 | [Verify update and delete coverage in change capture](../../knowledge/packs/phase-11/P11-09-cdc-identity.md) | 45, 47, 55 | [PostgreSQL • Logical replication publications](<https://www.postgresql.org/docs/current/logical-replication-publication.html>) |
| P11-10 | [Prevent duplicate IDs on the first insert after replication](../../knowledge/packs/phase-11/P11-10-sequences.md) | 45, 47, 55 | [PostgreSQL • Logical replication restrictions](<https://www.postgresql.org/docs/current/logical-replication-restrictions.html>) |
| P11-11 | [Prove replication catch-up at a cutover watermark](../../knowledge/packs/phase-11/P11-11-replication-readiness.md) | 55, 47, 45 | [PostgreSQL • Logical replication monitoring](<https://www.postgresql.org/docs/current/logical-replication-monitoring.html>) |
| P11-12 | [Decide whether migration validation is actually complete](../../knowledge/packs/phase-11/P11-12-validation-exceptions.md) | 47, 10, 60 | [AWS DMS • Data validation](<https://docs.aws.amazon.com/dms/latest/userguide/CHAP_Validating.html>) |
| P11-13 | [Rehearse transfer of write authority and return decisions](../../knowledge/packs/phase-11/P11-13-write-handoff.md) | 55, 47, 02, 11 | [AWS Prescriptive Guidance • Cutover stage](<https://docs.aws.amazon.com/prescriptive-guidance/latest/best-practices-migration-cutover/cutover-stage.html>) |
| P11-14 | [Measure recovery from a base backup and archived changes](../../knowledge/packs/phase-11/P11-14-restore-drill.md) | 55, 45, 47 | [PostgreSQL • Continuous archiving and point-in-time recovery](<https://www.postgresql.org/docs/current/continuous-archiving.html>) |

## Phase 12 · Architecture and integration

[Pack guide](../../knowledge/packs/phase-12/README.md) · Version 1.0.1 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P12-01 | [Isolate legacy status codes behind a new service adapter](../../knowledge/packs/phase-12/P12-01-translation-adapter.md) | 44, 46, 59 | [Microsoft • Anti-Corruption Layer](<https://learn.microsoft.com/en-us/azure/architecture/patterns/anti-corruption-layer>) |
| P12-02 | [Preserve Protocol Buffers field identity across versions](../../knowledge/packs/phase-12/P12-02-protobuf-evolution.md) | 44, 59, 10 | [Protocol Buffers • Proto3 language guide](<https://protobuf.dev/programming-guides/proto3/>) |
| P12-03 | [Check deployed consumer and provider combinations](../../knowledge/packs/phase-12/P12-03-pact-matrix.md) | 59, 10, 11 | [Pact • Can I Deploy](<https://docs.pact.io/pact_broker/can_i_deploy>) |
| P12-04 | [Define message contracts from each application’s perspective](../../knowledge/packs/phase-12/P12-04-asyncapi-channels.md) | 44, 59, 10 | [AsyncAPI • Specification 3.0.0](<https://www.asyncapi.com/docs/reference/specification/v3.0.0>) |
| P12-05 | [Separate event identity from workflow correlation](../../knowledge/packs/phase-12/P12-05-event-identity.md) | 59, 44, 55 | [CloudEvents • Specification 1.0.2](<https://github.com/cloudevents/spec/blob/v1.0.2/cloudevents/spec.md>) |
| P12-06 | [Recover a committed change when event publication fails](../../knowledge/packs/phase-12/P12-06-transactional-outbox.md) | 45, 59, 55 | [AWS • Transactional outbox](<https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html>) |
| P12-07 | [Undo completed workflow steps without erasing later changes](../../knowledge/packs/phase-12/P12-07-compensation.md) | 44, 45, 59 | [Microsoft • Compensating Transaction](<https://learn.microsoft.com/en-us/azure/architecture/patterns/compensating-transaction>) |
| P12-08 | [Stop downstream RPCs when the client times out](../../knowledge/packs/phase-12/P12-08-grpc-deadlines.md) | 59, 49, 55 | [gRPC • Deadlines](<https://grpc.io/docs/guides/deadlines/>) |
| P12-09 | [Probe a recovering dependency without flooding it](../../knowledge/packs/phase-12/P12-09-circuit-breaker.md) | 55, 59, 49 | [Microsoft • Circuit Breaker](<https://learn.microsoft.com/en-us/azure/architecture/patterns/circuit-breaker>) |
| P12-10 | [Protect critical traffic from slow background work](../../knowledge/packs/phase-12/P12-10-bulkhead.md) | 49, 55, 44 | [Microsoft • Bulkhead](<https://learn.microsoft.com/en-us/azure/architecture/patterns/bulkhead>) |
| P12-11 | [Distinguish broker confirmation from consumer completion](../../knowledge/packs/phase-12/P12-11-rabbitmq-confirms.md) | 59, 55, 10 | [RabbitMQ • Acknowledgements and confirms](<https://www.rabbitmq.com/docs/confirms>) |
| P12-12 | [Quarantine poison messages and control redrive](../../knowledge/packs/phase-12/P12-12-dead-letter.md) | 55, 59, 10 | [AWS • Amazon SQS dead-letter queues](<https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html>) |
| P12-13 | [Traverse a collection without dropping short pages](../../knowledge/packs/phase-12/P12-13-pagination.md) | 59, 45, 10 | [Google • AIP-158 Pagination](<https://google.aip.dev/158>) |
| P12-14 | [Track accepted background jobs to a terminal outcome](../../knowledge/packs/phase-12/P12-14-async-job.md) | 59, 44, 42 | [Microsoft • Asynchronous Request-Reply](<https://learn.microsoft.com/en-us/azure/architecture/patterns/async-request-reply>) |

## Phase 13 · Test strategy and release gates

[Pack guide](../../knowledge/packs/phase-13/README.md) · Version 1.0.1 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P13-01 | [Detect a generated test that accepts a wrong production answer](../../knowledge/packs/phase-13/P13-01-independent-oracle.md) | 10, 60, 41 | [Google Testing Blog • Logic in tests](<https://testing.googleblog.com/2014/07/testing-on-toilet-dont-put-logic-in.html>) |
| P13-02 | [Turn adjacent boundary values into explicit test cases](../../knowledge/packs/phase-13/P13-02-boundary-table.md) | 10, 40, 14 | [pytest • Parametrization](<https://docs.pytest.org/en/stable/how-to/parametrize.html>) |
| P13-03 | [Reduce a test matrix with pairwise coverage and targeted interactions](../../knowledge/packs/phase-13/P13-03-interaction-coverage.md) | 10, 40, 60 | [NIST • SP 800-142](<https://csrc.nist.gov/pubs/sp/800/142/final>) |
| P13-04 | [Find untested decisions behind high line coverage](../../knowledge/packs/phase-13/P13-04-branch-evidence.md) | 10, 50, 14 | [Coverage.py • Branch measurement](<https://coverage.readthedocs.io/en/latest/branch.html>) |
| P13-05 | [Explain a coverage jump when an untested package disappears](../../knowledge/packs/phase-13/P13-05-coverage-scope.md) | 10, 50, 41 | [Coverage.py • Specifying source files](<https://coverage.readthedocs.io/en/latest/source.html>) |
| P13-06 | [Distinguish a surviving mutant from missing test coverage](../../knowledge/packs/phase-13/P13-06-mutation-survivors.md) | 10, 60, 15 | [Stryker • Mutant states and metrics](<https://stryker-mutator.io/docs/mutation-testing-elements/mutant-states-and-metrics/>) |
| P13-07 | [Separate skipped tests from expected and unexpected outcomes](../../knowledge/packs/phase-13/P13-07-expected-failures.md) | 10, 41, 14 | [pytest • Skip and xfail](<https://docs.pytest.org/en/stable/how-to/skipping.html>) |
| P13-08 | [Verify fixture cleanup when setup fails halfway](../../knowledge/packs/phase-13/P13-08-fixture-cleanup.md) | 10, 40, 14 | [pytest • Fixtures](<https://docs.pytest.org/en/stable/how-to/fixtures.html>) |
| P13-09 | [Require evidence for every supported CI configuration](../../knowledge/packs/phase-13/P13-09-matrix-completeness.md) | 10, 48, 60 | [GitHub Actions • Job matrices](<https://docs.github.com/en/actions/how-tos/write-workflows/choose-what-workflows-do/run-job-variations>) |
| P13-10 | [Check what a WebKit pass proves about Safari on an iPhone](../../knowledge/packs/phase-13/P13-10-browser-parity.md) | 10, 48, 58 | [Playwright • Browsers](<https://playwright.dev/docs/browsers>) |
| P13-11 | [Qualify native and emulated CPU targets separately](../../knowledge/packs/phase-13/P13-11-native-architecture.md) | 09, 48, 49 | [Docker • Multi-platform builds](<https://docs.docker.com/build/building/multi-platform/>) |
| P13-12 | [Test repeated local clock times at daylight saving fallback](../../knowledge/packs/phase-13/P13-12-timezone-parity.md) | 14, 53, 10 | [Python • zoneinfo](<https://docs.python.org/3/library/zoneinfo.html>) |
| P13-13 | [Gate a workload on latency and failures together](../../knowledge/packs/phase-13/P13-13-performance-thresholds.md) | 49, 55, 41 | [Grafana k6 • Thresholds](<https://grafana.com/docs/k6/latest/using-k6/thresholds/>) |
| P13-14 | [Prevent deployment approval reuse across different builds](../../knowledge/packs/phase-13/P13-14-deployment-review.md) | 11, 08, 60 | [GitHub Actions • Reviewing deployments](<https://docs.github.com/en/actions/how-tos/deploy/configure-and-manage-deployments/review-deployments>) |

## Phase 14 · Desktop packaging and offline operation

[Pack guide](../../knowledge/packs/phase-14/README.md) · Version 1.0.1 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P14-01 | [Qualify an assisted Windows installer on a clean profile](../../knowledge/packs/phase-14/P14-01-install-scope.md) | 11, 48, 10 | [electron-builder • NSIS](<https://www.electron.build/docs/nsis/>) |
| P14-02 | [Locate resources that cannot run inside an ASAR archive](../../knowledge/packs/phase-14/P14-02-asar-layout.md) | 48, 11, 15 | [Electron • ASAR archives](<https://www.electronjs.org/docs/latest/tutorial/asar-archives>) |
| P14-03 | [Match a native Node addon to the packaged Electron runtime](../../knowledge/packs/phase-14/P14-03-electron-abi.md) | 48, 15, 39 | [Electron • Native Node modules](<https://www.electronjs.org/docs/latest/tutorial/using-native-node-modules>) |
| P14-04 | [Preserve desktop settings across a product rename](../../knowledge/packs/phase-14/P14-04-profile-paths.md) | 48, 47, 56 | [Electron • App paths](<https://www.electronjs.org/docs/latest/api/app>) |
| P14-05 | [Qualify a local Python wheelhouse with no registry access](../../knowledge/packs/phase-14/P14-05-wheelhouse.md) | 39, 14, 48 | [pip • pip install](<https://pip.pypa.io/en/stable/cli/pip_install/>) |
| P14-06 | [Verify transported container images before offline startup](../../knowledge/packs/phase-14/P14-06-offline-images.md) | 11, 48, 55 | [Docker • Image load](<https://docs.docker.com/reference/cli/docker/image/load/>) |
| P14-07 | [Distinguish local readiness from internet connectivity](../../knowledge/packs/phase-14/P14-07-offline-capability.md) | 48, 54, 10 | [Electron • Network status](<https://www.electronjs.org/docs/latest/api/net>) |
| P14-08 | [Plan credential recovery after a desktop profile restore](../../knowledge/packs/phase-14/P14-08-vault-restore.md) | 05, 48, 56 | [Electron • safeStorage](<https://www.electronjs.org/docs/latest/api/safe-storage>) |
| P14-09 | [Qualify the installed desktop update channel](../../knowledge/packs/phase-14/P14-09-update-channel.md) | 11, 48, 07 | [Electron • Updating applications](<https://www.electronjs.org/docs/latest/tutorial/updates>) |
| P14-10 | [Check Windows package identity across distribution channels](../../knowledge/packs/phase-14/P14-10-package-family.md) | 48, 11, 07 | [Microsoft • Windows package identity](<https://learn.microsoft.com/en-us/windows/apps/desktop/modernize/package-identity-overview>) |
| P14-11 | [Capture a consistent desktop SQLite backup while the app is open](../../knowledge/packs/phase-14/P14-11-sqlite-backup.md) | 45, 47, 55 | [SQLite • Online Backup API](<https://www.sqlite.org/backup.html>) |
| P14-12 | [Gate desktop schema upgrades on restore evidence](../../knowledge/packs/phase-14/P14-12-sqlite-upgrade.md) | 45, 47, 41 | [SQLite • PRAGMA reference](<https://www.sqlite.org/pragma.html>) |
| P14-13 | [Verify uninstall retention and clean reinstall behavior](../../knowledge/packs/phase-14/P14-13-uninstall-retention.md) | 48, 11, 56 | [electron-builder • NsisOptions](<https://www.electron.build/docs/api/electron-builder.Interface.NsisOptions/>) |
| P14-14 | [Collect offline desktop crash evidence without automatic uploads](../../knowledge/packs/phase-14/P14-14-crash-evidence.md) | 55, 48, 56 | [Electron • crashReporter](<https://www.electronjs.org/docs/latest/api/crash-reporter>) |

## Phase 15 · Secure delivery and privacy

[Pack guide](../../knowledge/packs/phase-15/README.md) · Version 1.0.0 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P15-01 | [Map trust changes across a delivery pipeline](../../knowledge/packs/phase-15/P15-01-trust-boundaries.md) | 05, 44, 48 | [OWASP • Threat modeling](<https://cheatsheetseries.owasp.org/cheatsheets/Threat_Modeling_Cheat_Sheet.html>) |
| P15-02 | [Verify a viewer cannot approve or publish an update](../../knowledge/packs/phase-15/P15-02-permission-review.md) | 05, 08, 10 | [OWASP • Authorization](<https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html>) |
| P15-03 | [Preserve project scope through search and queue processing](../../knowledge/packs/phase-15/P15-03-tenant-isolation.md) | 05, 06, 45 | [OWASP • Multi-tenant security](<https://cheatsheetseries.owasp.org/cheatsheets/Multi_Tenant_Security_Cheat_Sheet.html>) |
| P15-04 | [Promote an uploaded document only after review](../../knowledge/packs/phase-15/P15-04-upload-quarantine.md) | 05, 39, 06 | [OWASP • File upload](<https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html>) |
| P15-05 | [Scope application secrets to the consuming process](../../knowledge/packs/phase-15/P15-05-secret-delivery.md) | 05, 03, 11 | [OWASP • Secrets management](<https://cheatsheetseries.owasp.org/cheatsheets/Secrets_Management_Cheat_Sheet.html>) |
| P15-06 | [Separate build access from deployment approval](../../knowledge/packs/phase-15/P15-06-deployment-approval.md) | 07, 11, 08 | [GitHub Docs • Deployments and environments](<https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments>) |
| P15-07 | [Limit federated workflow identities to intended jobs](../../knowledge/packs/phase-15/P15-07-federated-jobs.md) | 05, 11, 48 | [GitHub Docs • OpenID Connect](<https://docs.github.com/en/actions/concepts/security/openid-connect>) |
| P15-08 | [Review third-party actions before granting workflow access](../../knowledge/packs/phase-15/P15-08-action-pinning.md) | 07, 39, 05 | [GitHub Docs • Secure use reference](<https://docs.github.com/en/actions/security-for-github-actions/security-guides/security-hardening-for-github-actions>) |
| P15-09 | [Minimize private context sent to a remote model](../../knowledge/packs/phase-15/P15-09-minimum-context.md) | 56, 06, 03 | [W3C • Privacy principles](<https://www.w3.org/TR/privacy-principles/>) |
| P15-10 | [Filter sensitive telemetry before export](../../knowledge/packs/phase-15/P15-10-telemetry-redaction.md) | 56, 55, 49 | [OpenTelemetry • Handling sensitive data](<https://opentelemetry.io/docs/security/handling-sensitive-data/>) |
| P15-11 | [Record permission decisions without copying private data](../../knowledge/packs/phase-15/P15-11-audit-events.md) | 08, 05, 56 | [OWASP • Logging](<https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html>) |
| P15-12 | [Choose storage rules for sensitive HTTP responses](../../knowledge/packs/phase-15/P15-12-http-storage.md) | 54, 56, 59 | [IETF • RFC 9111 HTTP caching](<https://www.rfc-editor.org/rfc/rfc9111.html>) |
| P15-13 | [Prevent private navigation details from leaving a page](../../knowledge/packs/phase-15/P15-13-referrer-policy.md) | 54, 56, 42 | [MDN • Referrer-Policy](<https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Referrer-Policy>) |
| P15-14 | [Constrain browser connection destinations by policy](../../knowledge/packs/phase-15/P15-14-browser-destinations.md) | 54, 05, 48 | [MDN • CSP connect-src](<https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Security-Policy/connect-src>) |

## Phase 16 · Operations and service recovery

[Pack guide](../../knowledge/packs/phase-16/README.md) · Version 1.0.1 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P16-01 | [Measure sustainable arrival rates without hiding saturation](../../knowledge/packs/phase-16/P16-01-arrival-rate.md) | 49, 55, 09 | [Grafana k6 • Open and closed models](<https://grafana.com/docs/k6/latest/using-k6/scenarios/concepts/open-vs-closed/>) |
| P16-02 | [Compute fleet latency percentiles from compatible measurements](../../knowledge/packs/phase-16/P16-02-tail-latency.md) | 49, 55 | [Prometheus • Histograms and summaries](<https://prometheus.io/docs/practices/histograms/>) |
| P16-03 | [Distinguish a container memory limit from host pressure](../../knowledge/packs/phase-16/P16-03-memory-headroom.md) | 09, 49, 55 | [Docker • Resource constraints](<https://docs.docker.com/engine/containers/resource_constraints/>) |
| P16-04 | [Estimate backlog drain time from net throughput](../../knowledge/packs/phase-16/P16-04-queue-drain.md) | 55, 49, 03 | [AWS • Scaling policy based on Amazon SQS](<https://docs.aws.amazon.com/autoscaling/ec2/userguide/as-using-sqs-queue.html>) |
| P16-05 | [Prevent pods restarting during a database outage](../../knowledge/packs/phase-16/P16-05-probe-states.md) | 48, 55, 11 | [Kubernetes • Liveness, readiness and startup probes](<https://kubernetes.io/docs/concepts/configuration/liveness-readiness-startup-probes/>) |
| P16-06 | [Group alert storms without suppressing unrelated incidents](../../knowledge/packs/phase-16/P16-06-alert-storm.md) | 55, 48 | [Prometheus • Alertmanager](<https://prometheus.io/docs/alerting/latest/alertmanager/>) |
| P16-07 | [Transfer incident command without losing decisions](../../knowledge/packs/phase-16/P16-07-incident-command.md) | 55, 02, 51 | [Google SRE • Managing incidents](<https://sre.google/sre-book/managing-incidents/>) |
| P16-08 | [Distinguish a deployment regression from an upstream outage](../../knowledge/packs/phase-16/P16-08-incident-timeline.md) | 55, 49, 60 | [Google SRE • Effective troubleshooting](<https://sre.google/sre-book/effective-troubleshooting/>) |
| P16-09 | [Decide whether to pause a canary rollout](../../knowledge/packs/phase-16/P16-09-canary-decision.md) | 11, 55, 49 | [Google SRE Workbook • Canarying releases](<https://sre.google/workbook/canarying-releases/>) |
| P16-10 | [Verify a PostgreSQL physical base backup before restore](../../knowledge/packs/phase-16/P16-10-pg-backup.md) | 45, 55, 11 | [PostgreSQL • pg_verifybackup](<https://www.postgresql.org/docs/current/app-pgverifybackup.html>) |
| P16-11 | [Classify Redis recovery data before resuming workers](../../knowledge/packs/phase-16/P16-11-redis-recovery.md) | 55, 48, 03 | [Redis • Persistence](<https://redis.io/docs/latest/operate/oss_and_stack/management/persistence/>) |
| P16-12 | [Recover an exact version of a stored artifact](../../knowledge/packs/phase-16/P16-12-object-restore.md) | 55, 11, 07 | [Amazon S3 • Restoring previous versions](<https://docs.aws.amazon.com/AmazonS3/latest/userguide/RestoringPreviousVersions.html>) |
| P16-13 | [Measure recovery time and recovered data age independently](../../knowledge/packs/phase-16/P16-13-restore-drill.md) | 55, 45, 60 | [AWS Well-Architected • Periodic recovery testing](<https://docs.aws.amazon.com/wellarchitected/latest/reliability-pillar/rel_backing_up_data_periodic_recovery_testing_data.html>) |
| P16-14 | [Close incident actions with a repeatable prevention test](../../knowledge/packs/phase-16/P16-14-postmortem.md) | 55, 02, 51, 60 | [Google SRE • Postmortem culture](<https://sre.google/sre-book/postmortem-culture/>) |

## Phase 17 · Agent coordination and resource budgets

[Pack guide](../../knowledge/packs/phase-17/README.md) · Version 1.0.1 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P17-01 | [Schedule independent slices without a wave barrier](../../knowledge/packs/phase-17/P17-01-ready-work.md) | 02, 12, 18, 24, 30, 44 | [Python • graphlib](<https://docs.python.org/3/library/graphlib.html>) |
| P17-02 | [Cancel sibling tasks when a parallel mission stops](../../knowledge/packs/phase-17/P17-02-cancellation.md) | 03, 04, 41, 49 | [Python • asyncio tasks](<https://docs.python.org/3/library/asyncio-task.html>) |
| P17-03 | [Bound queued work when generation outruns QC](../../knowledge/packs/phase-17/P17-03-backpressure.md) | 03, 41, 49, 55 | [Python • asyncio queues](<https://docs.python.org/3/library/asyncio-queue.html>) |
| P17-04 | [Allocate concurrent provider slots fairly](../../knowledge/packs/phase-17/P17-04-permits.md) | 03, 04, 49 | [Python • asyncio synchronization primitives](<https://docs.python.org/3/library/asyncio-sync.html>) |
| P17-05 | [Apply an HTTP 429 cooldown to the right queue](../../knowledge/packs/phase-17/P17-05-rate-limit.md) | 03, 04, 55 | [IETF • RFC 6585](<https://www.rfc-editor.org/rfc/rfc6585.html>) |
| P17-06 | [Budget wall time across planning, generation and QC](../../knowledge/packs/phase-17/P17-06-deadline.md) | 02, 03, 04, 49 | [Python • monotonic clocks](<https://docs.python.org/3/library/time.html>) |
| P17-07 | [Recover an abandoned task without accepting stale output](../../knowledge/packs/phase-17/P17-07-worker-lease.md) | 03, 07, 55 | [PostgreSQL • SELECT locking clauses](<https://www.postgresql.org/docs/current/sql-select.html>) |
| P17-08 | [Prevent two agents spending the same remaining budget](../../knowledge/packs/phase-17/P17-08-spend-race.md) | 04, 03, 02 | [PostgreSQL • UPDATE and RETURNING](<https://www.postgresql.org/docs/current/sql-update.html>) |
| P17-09 | [Fit an assembled request inside model limits](../../knowledge/packs/phase-17/P17-09-request-fit.md) | 03, 04, 06 | [Google • Gemini token counting](<https://ai.google.dev/gemini-api/docs/tokens>) |
| P17-10 | [Choose which legacy repository files a specialist needs for a small change](../../knowledge/packs/phase-17/P17-10-context-selection.md) | 06, 44, 46 | [Google • Long context](<https://ai.google.dev/gemini-api/docs/long-context>) |
| P17-11 | [Validate a structured agent handoff before scheduling](../../knowledge/packs/phase-17/P17-11-handoff-schema.md) | 01, 02, 60 | [OpenAI • Structured outputs](<https://platform.openai.com/docs/guides/structured-outputs>) |
| P17-12 | [Estimate when more parallel coding workers make a mission slower](../../knowledge/packs/phase-17/P17-12-delegation.md) | 02, 12, 18, 24, 30 | [Anthropic • Building effective agents](<https://www.anthropic.com/engineering/building-effective-agents>) |
| P17-13 | [Compare model routes on accepted mission outcomes](../../knowledge/packs/phase-17/P17-13-routing-eval.md) | 02, 04, 60 | [OpenAI • Evaluation best practices](<https://platform.openai.com/docs/guides/evaluation-best-practices>) |
| P17-14 | [Find older playbooks missing from a catalog beyond 200 documents](../../knowledge/packs/phase-17/P17-14-search-depth.md) | 06, 45, 60 | [PostgreSQL • Text search controls](<https://www.postgresql.org/docs/current/textsearch-controls.html>) |

## Phase 18 · Production readiness and handover

[Pack guide](../../knowledge/packs/phase-18/README.md) · Version 1.0.0 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P18-01 | [Define the production launch boundary](../../knowledge/packs/phase-18/P18-01-launch-scope.md) | 02, 44, 55 | [Google SRE • Launch coordination checklist](<https://sre.google/sre-book/launch-checklist/>) |
| P18-02 | [Confirm who owns the live service after handover](../../knowledge/packs/phase-18/P18-02-ownership-transfer.md) | 55, 02, 11 | [Google SRE • Production service practices](<https://sre.google/sre-book/service-best-practices/>) |
| P18-03 | [Qualify the whole service journey before going live](../../knowledge/packs/phase-18/P18-03-journey-qualification.md) | 01, 10, 60 | [GOV.UK • How the live phase works](<https://www.gov.uk/service-manual/agile-delivery/how-the-live-phase-works>) |
| P18-04 | [Observe unassisted operator acceptance](../../knowledge/packs/phase-18/P18-04-operator-observation.md) | 01, 42, 10 | [GOV.UK • Moderated usability testing](<https://www.gov.uk/service-manual/user-research/using-moderated-usability-testing>) |
| P18-05 | [Document accessibility evaluation scope and exclusions](../../knowledge/packs/phase-18/P18-05-accessibility-scope.md) | 52, 42, 60 | [W3C WAI • WCAG-EM overview](<https://www.w3.org/WAI/test-evaluate/conformance/wcag-em/>) |
| P18-06 | [Help someone complete a digital task without sharing a password](../../knowledge/packs/phase-18/P18-06-assisted-service.md) | 01, 52, 56 | [GOV.UK • Assisted digital support](<https://www.gov.uk/service-manual/helping-people-to-use-your-service/designing-assisted-digital>) |
| P18-07 | [Capture feedback from failed and completed journeys](../../knowledge/packs/phase-18/P18-07-feedback-baseline.md) | 01, 42, 56 | [GOV.UK • Measuring user satisfaction](<https://www.gov.uk/service-manual/measuring-success/measuring-user-satisfaction>) |
| P18-08 | [Tailor training to each operational role](../../knowledge/packs/phase-18/P18-08-training-audience.md) | 51, 01, 55 | [Google Technical Writing • Audience](<https://developers.google.com/tech-writing/one/audience>) |
| P18-09 | [Validate an operator runbook with a cold reader](../../knowledge/packs/phase-18/P18-09-runbook-rehearsal.md) | 51, 55, 10 | [Google developer style • Procedures](<https://developers.google.com/style/procedures>) |
| P18-10 | [Qualify a trainee for independent support duty](../../knowledge/packs/phase-18/P18-10-support-readiness.md) | 55, 51, 02 | [Google SRE • Accelerating SREs to on-call](<https://sre.google/sre-book/accelerating-sre-on-call/>) |
| P18-11 | [Make help channels discoverable from the delivered product](../../knowledge/packs/phase-18/P18-11-support-entry.md) | 51, 01, 07 | [GitHub Docs • Support resources](<https://docs.github.com/en/communities/setting-up-your-project-for-healthy-contributions/adding-support-resources-to-your-project>) |
| P18-12 | [Design bug report fields for support to reproduce failures safely](../../knowledge/packs/phase-18/P18-12-defect-intake.md) | 10, 51, 56 | [GitHub Docs • Issue form syntax](<https://docs.github.com/en/communities/using-templates-to-encourage-useful-issues-and-pull-requests/syntax-for-issue-forms>) |
| P18-13 | [Record a release decision when evidence disagrees](../../knowledge/packs/phase-18/P18-13-go-no-go.md) | 02, 11, 60 | [Google SRE • Reliable product launches](<https://sre.google/sre-book/reliable-product-launches/>) |
| P18-14 | [Plan retirement and handover of a superseded service](../../knowledge/packs/phase-18/P18-14-retirement.md) | 01, 46, 55, 56 | [GOV.UK • Retiring your service](<https://www.gov.uk/service-manual/agile-delivery/retiring-your-service>) |

## Phase 19 · Advanced architecture and design patterns

[Pack guide](../../knowledge/packs/phase-19/README.md) · Version 1.0.1 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P19-01 | [Choose a modular monolith or services for a legacy inventory export](../../knowledge/packs/phase-19/P19-01-modular.md) | 02, 01, 44 | [Martin Fowler · Monolith First](<https://martinfowler.com/bliki/MonolithFirst.html>) |
| P19-02 | [Invert dependencies with inventory ports and adapters](../../knowledge/packs/phase-19/P19-02-ports.md) | 44, 01, 02 | [Microsoft · Common web application architectures - .NET](<https://learn.microsoft.com/en-us/dotnet/architecture/modern-web-apps-azure/common-web-application-architectures>) |
| P19-03 | [Diagnose a stale CQRS read model after import](../../knowledge/packs/phase-19/P19-03-cqrs.md) | 01, 44, 02, 41 | [Microsoft · CQRS Pattern](<https://learn.microsoft.com/en-us/azure/architecture/patterns/cqrs>) |
| P19-04 | [Separate bounded contexts for warehouse and sales](../../knowledge/packs/phase-19/P19-04-contexts.md) | 44, 01, 46 | [Martin Fowler · Bounded Context](<https://martinfowler.com/bliki/BoundedContext.html>) |
| P19-05 | [Choose the aggregate root for stock reservations](../../knowledge/packs/phase-19/P19-05-aggregate.md) | 44, 45, 10 | [Martin Fowler · DDD Aggregate](<https://martinfowler.com/bliki/DDD_Aggregate.html>) |
| P19-06 | [Scope .NET dependency injection for a singleton worker with a scoped database context](../../knowledge/packs/phase-19/P19-06-lifetimes.md) | 27, 44, 10 | [Microsoft · Dependency injection guidelines - .NET](<https://learn.microsoft.com/en-us/dotnet/core/extensions/dependency-injection-guidelines>) |
| P19-07 | [Enforce Java layer dependencies with ArchUnit](../../knowledge/packs/phase-19/P19-07-archunit.md) | 26, 50, 44 | [ArchUnit User Guide](<https://www.archunit.org/userguide/html/000_Index.html>) |
| P19-08 | [Rebuild event sourced state without repeating effects](../../knowledge/packs/phase-19/P19-08-replay.md) | 44, 45, 10 | [Microsoft · Event Sourcing Pattern](<https://learn.microsoft.com/en-us/azure/architecture/patterns/event-sourcing>) |
| P19-09 | [Move legacy reads behind a strangler facade](../../knowledge/packs/phase-19/P19-09-strangler.md) | 46, 44, 59 | [Microsoft · Strangler Fig Pattern](<https://learn.microsoft.com/en-us/azure/architecture/patterns/strangler-fig>) |
| P19-10 | [Refresh a materialized view without partial totals](../../knowledge/packs/phase-19/P19-10-view.md) | 45, 44, 49 | [Microsoft · Materialized View Pattern](<https://learn.microsoft.com/en-us/azure/architecture/patterns/materialized-view>) |
| P19-11 | [Trace stale cache-aside reads after invalidation](../../knowledge/packs/phase-19/P19-11-cache.md) | 49, 44, 45 | [Microsoft · Cache-Aside Pattern](<https://learn.microsoft.com/en-us/azure/architecture/patterns/cache-aside>) |
| P19-12 | [Decide when clients need separate backends](../../knowledge/packs/phase-19/P19-12-bff.md) | 44, 58, 42 | [Microsoft · Backends for Frontends Pattern](<https://learn.microsoft.com/en-us/azure/architecture/patterns/backends-for-frontends>) |
| P19-13 | [Handle partial gateway aggregation failures](../../knowledge/packs/phase-19/P19-13-gateway.md) | 59, 44, 10 | [Microsoft · Gateway Aggregation Pattern](<https://learn.microsoft.com/en-us/azure/architecture/patterns/gateway-aggregation>) |
| P19-14 | [Place a telemetry sidecar beside a worker](../../knowledge/packs/phase-19/P19-14-sidecar.md) | 48, 55, 44 | [Microsoft · Sidecar Pattern](<https://learn.microsoft.com/en-us/azure/architecture/patterns/sidecar>) |
| P19-15 | [Transfer oversized payloads with a claim check](../../knowledge/packs/phase-19/P19-15-claims.md) | 59, 48, 44 | [Microsoft · Claim Check pattern](<https://learn.microsoft.com/en-us/azure/architecture/patterns/claim-check>) |
| P19-16 | [Restart pipes and filters at a safe boundary](../../knowledge/packs/phase-19/P19-16-filters.md) | 44, 47, 10 | [Microsoft · Pipes and Filters pattern](<https://learn.microsoft.com/en-us/azure/architecture/patterns/pipes-and-filters>) |
| P19-17 | [Prevent starvation in priority queues](../../knowledge/packs/phase-19/P19-17-priority.md) | 49, 55, 10 | [Microsoft · Priority Queue Pattern](<https://learn.microsoft.com/en-us/azure/architecture/patterns/priority-queue>) |
| P19-18 | [Scale competing consumers without reordering records](../../knowledge/packs/phase-19/P19-18-consumers.md) | 44, 49, 59 | [Microsoft · Competing Consumers Pattern](<https://learn.microsoft.com/en-us/azure/architecture/patterns/competing-consumers>) |
| P19-19 | [Fence a former leader after lease expiry](../../knowledge/packs/phase-19/P19-19-election.md) | 55, 44, 48 | [Microsoft · Leader Election Pattern](<https://learn.microsoft.com/en-us/azure/architecture/patterns/leader-election>) |
| P19-20 | [Select a shard key for uneven tenants](../../knowledge/packs/phase-19/P19-20-shards.md) | 45, 49, 44 | [Microsoft · Sharding Pattern](<https://learn.microsoft.com/en-us/azure/architecture/patterns/sharding>) |

## Phase 20 · Frameworks, libraries and SDKs

[Pack guide](../../knowledge/packs/phase-20/README.md) · Version 1.0.0 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P20-01 | [Reset a React editor when record identity changes](../../knowledge/packs/phase-20/P20-01-react-identity.md) | 15, 42 | [React component state identity](<https://react.dev/learn/preserving-and-resetting-state>) |
| P20-02 | [Read a React external store without unstable snapshots](../../knowledge/packs/phase-20/P20-02-react-snapshot.md) | 15, 49 | [React useSyncExternalStore](<https://react.dev/reference/react/useSyncExternalStore>) |
| P20-03 | [Choose a Next.js server or client component](../../knowledge/packs/phase-20/P20-03-next-boundary.md) | 15, 44 | [Next.js Server and Client Components](<https://nextjs.org/docs/app/getting-started/server-and-client-components>) |
| P20-04 | [Select a Next.js cache invalidation strategy after editing](../../knowledge/packs/phase-20/P20-04-next-freshness.md) | 15, 45 | [Next.js revalidation](<https://nextjs.org/docs/app/getting-started/revalidating>) |
| P20-05 | [Cancel stale Vue watcher work](../../knowledge/packs/phase-20/P20-05-vue-watchers.md) | 15, 42 | [Vue watchers](<https://vuejs.org/guide/essentials/watchers.html>) |
| P20-06 | [Test Angular HTTP requests without a live backend](../../knowledge/packs/phase-20/P20-06-angular-http.md) | 15, 10 | [Angular HTTP testing](<https://angular.dev/guide/http/testing>) |
| P20-07 | [Own shared resources through FastAPI lifespan](../../knowledge/packs/phase-20/P20-07-fastapi-lifespan.md) | 14, 55 | [FastAPI lifespan](<https://fastapi.tiangolo.com/advanced/lifespan/>) |
| P20-08 | [Filter FastAPI output through a response model](../../knowledge/packs/phase-20/P20-08-fastapi-response.md) | 14, 05 | [FastAPI response models](<https://fastapi.tiangolo.com/tutorial/response-model/>) |
| P20-09 | [Delay Django side effects until a transaction commits](../../knowledge/packs/phase-20/P20-09-django-commit.md) | 14, 45 | [Django 5.2 transactions](<https://docs.djangoproject.com/en/5.2/topics/db/transactions/>) |
| P20-10 | [Isolate Flask configurations using application factories](../../knowledge/packs/phase-20/P20-10-flask-factory.md) | 14, 10 | [Flask application factories](<https://flask.palletsprojects.com/en/stable/patterns/appfactories/>) |
| P20-11 | [Diagnose ASP.NET Core middleware short circuits](../../knowledge/packs/phase-20/P20-11-aspnet-order.md) | 27, 59 | [ASP.NET Core middleware](<https://learn.microsoft.com/en-us/aspnet/core/fundamentals/middleware/?view=aspnetcore-10.0>) |
| P20-12 | [Choose named or typed HTTP clients in .NET](../../knowledge/packs/phase-20/P20-12-dotnet-clients.md) | 27, 59 | [Microsoft IHttpClientFactory](<https://learn.microsoft.com/en-us/dotnet/core/extensions/httpclient-factory>) |
| P20-13 | [Explain Spring Boot configuration overrides](../../knowledge/packs/phase-20/P20-13-spring-config.md) | 26, 48 | [Spring Boot externalized configuration](<https://docs.spring.io/spring-boot/reference/features/external-config.html>) |
| P20-14 | [Choose Spring Boot slice or full context tests](../../knowledge/packs/phase-20/P20-14-spring-tests.md) | 26, 10 | [Spring Boot application testing](<https://docs.spring.io/spring-boot/reference/testing/spring-boot-applications.html>) |
| P20-15 | [Respect Node writable stream backpressure](../../knowledge/packs/phase-20/P20-15-node-streams.md) | 15, 49 | [Node.js streams](<https://nodejs.org/api/stream.html>) |
| P20-16 | [Route Express async failures to one error handler](../../knowledge/packs/phase-20/P20-16-express-errors.md) | 15, 59 | [Express error handling](<https://expressjs.com/en/guide/error-handling.html>) |
| P20-17 | [Register Electron custom protocols on the correct session](../../knowledge/packs/phase-20/P20-17-electron-protocol.md) | 48, 15 | [Electron protocol](<https://www.electronjs.org/docs/latest/api/protocol>) |
| P20-18 | [Define a Tauri command bridge with typed results](../../knowledge/packs/phase-20/P20-18-tauri-commands.md) | 48, 22, 15 | [Tauri calling Rust](<https://v2.tauri.app/develop/calling-rust/>) |
| P20-19 | [Align Flutter platform channels across host implementations](../../knowledge/packs/phase-20/P20-19-flutter-channel.md) | 58, 59 | [Flutter platform channels](<https://docs.flutter.dev/platform-integration/platform-channels>) |
| P20-20 | [Regenerate React Native TurboModule bindings](../../knowledge/packs/phase-20/P20-20-rn-codegen.md) | 58, 15 | [React Native Turbo Native Modules](<https://reactnative.dev/docs/turbo-native-modules-introduction>) |
| P20-21 | [Align Phaser canvas scaling with pointer selection](../../knowledge/packs/phase-20/P20-21-phaser-scale.md) | 57, 15, 42 | [Phaser Scale Manager](<https://docs.phaser.io/phaser/concepts/scale-manager>) |
| P20-22 | [Load external images into a Godot runtime](../../knowledge/packs/phase-20/P20-22-godot-runtime.md) | 57, 48 | [Godot runtime file loading](<https://docs.godotengine.org/en/stable/tutorials/io/runtime_file_loading_and_saving.html>) |
| P20-23 | [Separate TanStack Query caches by request identity](../../knowledge/packs/phase-20/P20-23-query-keys.md) | 15, 59 | [TanStack Query keys](<https://tanstack.com/query/v5/docs/framework/react/guides/query-keys>) |
| P20-24 | [Handle transformed Zod schema results](../../knowledge/packs/phase-20/P20-24-zod-boundary.md) | 15, 10 | [Zod basics](<https://zod.dev/basics>) |
| P20-25 | [Select the appropriate Python gRPC streaming shape](../../knowledge/packs/phase-20/P20-25-grpc-stream.md) | 14, 59 | [gRPC Python basics](<https://grpc.io/docs/languages/python/basics/>) |

## Phase 21 · Database engineering and optimization

[Pack guide](../../knowledge/packs/phase-21/README.md) · Version 1.0.0 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P21-01 | [Normalize supplier facts without rewriting invoice history](../../knowledge/packs/phase-21/P21-01-supplier-history.md) | 45, 44 | [Microsoft • Database normalization](<https://learn.microsoft.com/en-us/office/troubleshoot/access/database-normalization-description>) |
| P21-02 | [Enforce cross-row invariants with PostgreSQL constraints](../../knowledge/packs/phase-21/P21-02-reservation-key.md) | 45, 10 | [PostgreSQL • Constraints](<https://www.postgresql.org/docs/current/ddl-constraints.html>) |
| P21-03 | [Read PostgreSQL execution plans before changing a query](../../knowledge/packs/phase-21/P21-03-plan-scorecard.md) | 45, 49 | [PostgreSQL • Using EXPLAIN](<https://www.postgresql.org/docs/current/using-explain.html>) |
| P21-04 | [Correct correlated-column selectivity estimates](../../knowledge/packs/phase-21/P21-04-correlated-filters.md) | 45, 49 | [PostgreSQL • Planner statistics](<https://www.postgresql.org/docs/current/planner-stats.html>) |
| P21-05 | [Choose a partial index for active work only](../../knowledge/packs/phase-21/P21-05-partial-index.md) | 45, 49 | [PostgreSQL • Partial indexes](<https://www.postgresql.org/docs/current/indexes-partial.html>) |
| P21-06 | [Prove range partition pruning at month boundaries](../../knowledge/packs/phase-21/P21-06-range-pruning.md) | 45, 55 | [PostgreSQL • Table partitioning](<https://www.postgresql.org/docs/current/ddl-partitioning.html>) |
| P21-07 | [Reconcile PostgreSQL logical replication conflicts](../../knowledge/packs/phase-21/P21-07-subscriber-conflicts.md) | 45, 55, 47 | [PostgreSQL • Logical replication conflicts](<https://www.postgresql.org/docs/current/logical-replication-conflicts.html>) |
| P21-08 | [Isolate SQL Server plan regressions with Query Store](../../knowledge/packs/phase-21/P21-08-query-store.md) | 45, 49, 55 | [Microsoft • Query Store monitoring](<https://learn.microsoft.com/en-us/sql/relational-databases/performance/monitoring-performance-by-using-the-query-store?view=sql-server-ver17>) |
| P21-09 | [Select included columns for a SQL Server covering index](../../knowledge/packs/phase-21/P21-09-included-columns.md) | 45, 49 | [Microsoft • Included columns](<https://learn.microsoft.com/en-us/sql/relational-databases/indexes/create-indexes-with-included-columns?view=sql-server-ver17>) |
| P21-10 | [Choose statement or transaction snapshots in SQL Server](../../knowledge/packs/phase-21/P21-10-sqlserver-snapshots.md) | 45, 44, 10 | [Microsoft • Transaction locking and row versioning](<https://learn.microsoft.com/en-us/sql/relational-databases/sql-server-transaction-locking-and-row-versioning-guide?view=sql-server-ver17>) |
| P21-11 | [Order MySQL composite index columns for mixed queries](../../knowledge/packs/phase-21/P21-11-mysql-key-order.md) | 45, 49 | [MySQL 8.4 • Multiple-column indexes](<https://dev.mysql.com/doc/refman/8.4/en/multiple-column-indexes.html>) |
| P21-12 | [Recover an InnoDB deadlock without double posting](../../knowledge/packs/phase-21/P21-12-innodb-deadlock.md) | 45, 59, 10 | [MySQL 8.4 • InnoDB deadlocks](<https://dev.mysql.com/doc/refman/8.4/en/innodb-deadlocks-handling.html>) |
| P21-13 | [Gate MySQL replica reads on an executed GTID](../../knowledge/packs/phase-21/P21-13-gtid-read.md) | 45, 55, 59 | [MySQL 8.4 • GTID functions](<https://dev.mysql.com/doc/refman/8.4/en/gtid-functions.html>) |
| P21-14 | [Diagnose SQLite temporary sorting in desktop lists](../../knowledge/packs/phase-21/P21-14-sqlite-sort.md) | 45, 48, 49 | [SQLite • EXPLAIN QUERY PLAN](<https://www.sqlite.org/eqp.html>) |
| P21-15 | [Verify SQLite foreign keys on every connection](../../knowledge/packs/phase-21/P21-15-sqlite-fk.md) | 45, 48, 10 | [SQLite • Foreign key support](<https://www.sqlite.org/foreignkeys.html>) |
| P21-16 | [Recover a stale SQLite WAL reader before writing](../../knowledge/packs/phase-21/P21-16-sqlite-snapshot.md) | 45, 48, 41 | [SQLite • Isolation](<https://www.sqlite.org/isolation.html>) |
| P21-17 | [Choose Redis eviction behavior for disposable caches](../../knowledge/packs/phase-21/P21-17-redis-eviction.md) | 55, 45, 44 | [Redis • Key eviction](<https://redis.io/docs/latest/develop/reference/eviction/>) |
| P21-18 | [Index Qdrant payload filters by field type](../../knowledge/packs/phase-21/P21-18-qdrant-filters.md) | 06, 45, 49 | [Qdrant • Indexing](<https://qdrant.tech/documentation/concepts/indexing/>) |
| P21-19 | [Choose Milvus consistency for newly inserted documents](../../knowledge/packs/phase-21/P21-19-milvus-visibility.md) | 06, 45, 60 | [Milvus • Consistency](<https://milvus.io/docs/consistency.md>) |
| P21-20 | [Find Neo4j traversal fan-out with PROFILE](../../knowledge/packs/phase-21/P21-20-neo4j-profile.md) | 45, 46, 49 | [Neo4j • Understanding query plans](<https://neo4j.com/docs/cypher-manual/current/planning-and-tuning/execution-plans/>) |

## Phase 22 · Enterprise application development

[Pack guide](../../knowledge/packs/phase-22/README.md) · Version 1.0.0 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P22-01 | [Route an inventory count discrepancy for approval](../../knowledge/packs/phase-22/P22-01-count-adjustment.md) | 01, 44, 10 | [ERPNext • Stock Reconciliation](<https://docs.frappe.io/erpnext/user/manual/en/stock-reconciliation>) |
| P22-02 | [Prevent double allocation of reserved stock](../../knowledge/packs/phase-22/P22-02-reservation-race.md) | 44, 45, 10 | [ERPNext • Stock Reservation](<https://docs.frappe.io/erpnext/user/manual/en/stock-reservation>) |
| P22-03 | [Account for goods in transit between warehouses](../../knowledge/packs/phase-22/P22-03-warehouse-transit.md) | 44, 47, 60 | [ERPNext • Stock Entry](<https://docs.frappe.io/erpnext/user/manual/en/stock-entry>) |
| P22-04 | [Exclude expired lots during order allocation](../../knowledge/packs/phase-22/P22-04-batch-eligibility.md) | 01, 44, 10 | [ERPNext • Batch](<https://docs.frappe.io/erpnext/user/manual/en/batch>) |
| P22-05 | [Trace serialized assets through returns](../../knowledge/packs/phase-22/P22-05-serial-return.md) | 47, 59, 60 | [ERPNext • Serial Number](<https://docs.frappe.io/erpnext/user/manual/en/serial-no>) |
| P22-06 | [Gate received goods on inspection results](../../knowledge/packs/phase-22/P22-06-lot-inspection.md) | 01, 10, 60 | [ERPNext • Quality Inspection](<https://docs.frappe.io/erpnext/user/manual/en/quality-inspection>) |
| P22-07 | [Separate accepted and rejected purchase quantities](../../knowledge/packs/phase-22/P22-07-receipt-buckets.md) | 44, 47, 10 | [ERPNext • Purchase Receipt](<https://docs.frappe.io/erpnext/user/manual/en/purchase-receipt>) |
| P22-08 | [Reverse a financial posting without erasing history](../../knowledge/packs/phase-22/P22-08-journal-reversal.md) | 45, 08, 60 | [Business Central • Reversing entries](<https://learn.microsoft.com/en-us/dynamics365/business-central/finance-how-reverse-journal-posting>) |
| P22-09 | [Enforce an accounting period close by document class](../../knowledge/packs/phase-22/P22-09-period-lock.md) | 01, 08, 10 | [ERPNext • Accounting Period](<https://docs.frappe.io/erpnext/user/manual/en/accounting-period>) |
| P22-10 | [Allocate partial payments across outstanding invoices](../../knowledge/packs/phase-22/P22-10-payment-allocation.md) | 45, 47, 60 | [ERPNext • Payment Reconciliation](<https://docs.frappe.io/erpnext/user/manual/en/payment-reconciliation>) |
| P22-11 | [Invalidate stale approval after an adjustment changes](../../knowledge/packs/phase-22/P22-11-approval-revision.md) | 01, 05, 10 | [ERPNext • Workflows](<https://docs.frappe.io/erpnext/user/manual/en/workflows>) |
| P22-12 | [Handle approval outcomes beyond yes and no](../../knowledge/packs/phase-22/P22-12-approval-responses.md) | 01, 44, 59 | [Power Automate • Custom approval responses](<https://learn.microsoft.com/en-us/power-automate/create-approval-response-options>) |
| P22-13 | [Review CRM duplicates without merging unrelated contacts](../../knowledge/packs/phase-22/P22-13-crm-duplicates.md) | 01, 47, 56 | [Dataverse • Duplicate detection rules](<https://learn.microsoft.com/en-us/power-platform/admin/set-up-duplicate-detection-rules-keep-data-clean>) |
| P22-14 | [Prevent external CRM sync from creating duplicate records](../../knowledge/packs/phase-22/P22-14-crm-upsert.md) | 59, 45, 10 | [Dataverse • Upsert](<https://learn.microsoft.com/en-us/power-apps/developer/data-platform/use-upsert-insert-update-record>) |
| P22-15 | [Keep lead qualification linked to existing accounts](../../knowledge/packs/phase-22/P22-15-lead-links.md) | 01, 59, 10 | [Dynamics 365 Sales • Lead qualification](<https://learn.microsoft.com/en-us/dynamics365/sales/qualify-lead-convert-opportunity-sales>) |
| P22-16 | [Distinguish tenant suspension from permanent offboarding](../../knowledge/packs/phase-22/P22-16-tenant-lifecycle.md) | 44, 56, 55 | [Azure Architecture Center • Tenant lifecycle](<https://learn.microsoft.com/en-us/azure/architecture/guide/multitenant/considerations/tenant-life-cycle>) |
| P22-17 | [Recalculate permissions after a record owner changes](../../knowledge/packs/phase-22/P22-17-record-ownership.md) | 05, 44, 10 | [Dataverse • Ownership-based security](<https://learn.microsoft.com/en-us/power-platform/admin/wp-security-cds>) |
| P22-18 | [Test tenant isolation on published analytics](../../knowledge/packs/phase-22/P22-18-analytics-isolation.md) | 05, 56, 60 | [Microsoft Fabric • Row-level security](<https://learn.microsoft.com/en-us/fabric/security/service-admin-row-level-security>) |
| P22-19 | [Choose reporting grain before aggregating order metrics](../../knowledge/packs/phase-22/P22-19-reporting-grain.md) | 45, 01, 60 | [Power BI • Star schema](<https://learn.microsoft.com/en-us/power-bi/guidance/star-schema>) |
| P22-20 | [Expose stale history after an incremental analytics refresh](../../knowledge/packs/phase-22/P22-20-historical-refresh.md) | 55, 45, 60 | [Power BI • Incremental refresh](<https://learn.microsoft.com/en-us/power-bi/connect-data/incremental-refresh-overview>) |

## Phase 23 · Advanced cybersecurity and cryptography

[Pack guide](../../knowledge/packs/phase-23/README.md) · Version 1.0.0 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P23-01 | [Select a native desktop sign-in return path](../../knowledge/packs/phase-23/P23-01-native-oauth-return.md) | 05, 48, 58 | [IETF RFC 8252 OAuth 2.0 for Native Apps](<https://www.rfc-editor.org/rfc/rfc8252.html>) |
| P23-02 | [Define refresh token renewal and forced reauthentication](../../knowledge/packs/phase-23/P23-02-refresh-token-renewal.md) | 05, 59, 10 | [IETF RFC 9700 OAuth 2.0 Security Best Current Practice](<https://www.rfc-editor.org/rfc/rfc9700.html>) |
| P23-03 | [Bind tenant sign-in configuration to an approved issuer](../../knowledge/packs/phase-23/P23-03-tenant-issuer-discovery.md) | 05, 44, 59 | [OpenID Connect Discovery 1.0 Errata Set 2](<https://openid.net/specs/openid-connect-discovery-1_0.html>) |
| P23-04 | [Preserve account identity when an SSO email changes](../../knowledge/packs/phase-23/P23-04-sso-account-parity.md) | 05, 45, 56 | [OpenID Connect Core 1.0 Errata Set 2](<https://openid.net/specs/openid-connect-core-1_0.html>) |
| P23-05 | [Separate API access tokens from sign-in assertions](../../knowledge/packs/phase-23/P23-05-api-token-profile.md) | 05, 59, 10 | [IETF RFC 9068 JWT Profile for OAuth 2.0 Access Tokens](<https://www.rfc-editor.org/rfc/rfc9068.html>) |
| P23-06 | [Coordinate federated logout across local sessions](../../knowledge/packs/phase-23/P23-06-federated-logout.md) | 05, 48, 59 | [OpenID Connect Back-Channel Logout 1.0 Errata Set 1](<https://openid.net/specs/openid-connect-backchannel-1_0.html>) |
| P23-07 | [Resolve competing SCIM directory updates](../../knowledge/packs/phase-23/P23-07-scim-write-conflicts.md) | 05, 45, 59 | [IETF RFC 7644 SCIM Protocol](<https://www.rfc-editor.org/rfc/rfc7644.html>) |
| P23-08 | [Assign responsibilities for federated assertion acceptance](../../knowledge/packs/phase-23/P23-08-federation-trust-record.md) | 05, 08, 44 | [NIST SP 800-63C-4 Federation and Assertions](<https://pages.nist.gov/800-63-4/sp800-63c.html>) |
| P23-09 | [Set a transport security profile for mixed clients](../../knowledge/packs/phase-23/P23-09-tls-client-profile.md) | 05, 54, 48 | [IETF RFC 9325 TLS and DTLS recommendations](<https://www.rfc-editor.org/rfc/rfc9325.html>) |
| P23-10 | [Verify TLS service names behind internal aliases](../../knowledge/packs/phase-23/P23-10-tls-service-name.md) | 05, 54, 59 | [IETF RFC 9525 Service Identity in TLS](<https://www.rfc-editor.org/rfc/rfc9525.html>) |
| P23-11 | [Separate mutual TLS client identity from token binding](../../knowledge/packs/phase-23/P23-11-mtls-token-binding.md) | 05, 54, 59 | [IETF RFC 8705 OAuth Mutual TLS and Certificate-Bound Access Tokens](<https://www.rfc-editor.org/rfc/rfc8705.html>) |
| P23-12 | [Decide whether HTTPS policy can cover every subdomain](../../knowledge/packs/phase-23/P23-12-hsts-subdomains.md) | 05, 54, 48 | [MDN Strict-Transport-Security](<https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Strict-Transport-Security>) |
| P23-13 | [Bind encrypted records to their intended metadata](../../knowledge/packs/phase-23/P23-13-tink-record-context.md) | 05, 45, 47 | [Google Tink Authenticated Encryption with Associated Data](<https://developers.google.com/tink/aead>) |
| P23-14 | [Draw the boundary between data keys and wrapping keys](../../knowledge/packs/phase-23/P23-14-cloud-kms-envelope.md) | 05, 44, 45 | [Google Cloud KMS Envelope encryption](<https://docs.cloud.google.com/kms/docs/envelope-encryption>) |
| P23-15 | [Constrain managed key use by encryption context](../../knowledge/packs/phase-23/P23-15-aws-kms-context.md) | 05, 08, 45 | [AWS KMS Encryption context](<https://docs.aws.amazon.com/kms/latest/developerguide/encrypt_context.html>) |
| P23-16 | [Rehearse recovery of a soft-deleted managed key](../../knowledge/packs/phase-23/P23-16-azure-key-recovery.md) | 05, 55, 11 | [Microsoft Learn Azure Key Vault soft-delete](<https://learn.microsoft.com/en-us/azure/key-vault/general/soft-delete-overview>) |
| P23-17 | [Require dependency evidence before managed key deletion](../../knowledge/packs/phase-23/P23-17-aws-key-retirement.md) | 05, 08, 55 | [AWS KMS Deleting AWS KMS keys](<https://docs.aws.amazon.com/kms/latest/developerguide/deleting-keys.html>) |
| P23-18 | [Evaluate workload hardening against a pinned pod profile](../../knowledge/packs/phase-23/P23-18-kubernetes-pod-profile.md) | 48, 05, 11 | [Kubernetes Pod Security Standards](<https://kubernetes.io/docs/concepts/security/pod-security-standards/>) |
| P23-19 | [Verify the permitted signer of a release image](../../knowledge/packs/phase-23/P23-19-cosign-signer-policy.md) | 07, 11, 05 | [Sigstore Cosign Verifying Signatures](<https://docs.sigstore.dev/cosign/verifying/verify/>) |
| P23-20 | [Handle expired trust metadata during offline upgrades](../../knowledge/packs/phase-23/P23-20-tuf-offline-expiry.md) | 48, 11, 05 | [The Update Framework Specification 1.0.37](<https://theupdateframework.github.io/specification/latest/>) |

## Phase 24 · Government and regulated software engineering

[Pack guide](../../knowledge/packs/phase-24/README.md) · Version 1.0.1 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P24-01 | [Pin a federal security and privacy control catalog](../../knowledge/packs/phase-24/P24-01-catalog.md) | 08, 05, 51 | [NIST SP 800-53 Rev. 5 Release 5.2.0](<https://csrc.nist.gov/pubs/sp/800/53/r5/upd1/final>) |
| P24-02 | [Select the starting baseline and document tailoring](../../knowledge/packs/phase-24/P24-02-baseline.md) | 08, 44, 56 | [NIST SP 800-53B Release 5.2.0](<https://csrc.nist.gov/pubs/sp/800/53/b/upd1/final>) |
| P24-03 | [Choose an assessment method for a shared control](../../knowledge/packs/phase-24/P24-03-assessment.md) | 08, 60, 10 | [NIST SP 800-53A Rev. 5 Release 5.2.0](<https://csrc.nist.gov/pubs/sp/800/53/a/r5/final>) |
| P24-04 | [Define the nonfederal CUI processing boundary](../../knowledge/packs/phase-24/P24-04-cui-boundary.md) | 08, 05, 56 | [NIST SP 800-171 Rev. 3](<https://csrc.nist.gov/pubs/sp/800/171/r3/final>) |
| P24-05 | [Collect objective evidence for an assigned CUI requirement](../../knowledge/packs/phase-24/P24-05-cui-evidence.md) | 08, 60, 51 | [NIST SP 800-171A Rev. 3](<https://csrc.nist.gov/pubs/sp/800/171/a/r3/final>) |
| P24-06 | [Evaluate FedRAMP scope by agency use case](../../knowledge/packs/phase-24/P24-06-fedramp-scope.md) | 08, 44, 01 | [OMB M-24-15 Section III Scope of FedRAMP](<https://www.whitehouse.gov/wp-content/uploads/2024/07/M-24-15-Modernizing-the-Federal-Risk-and-Authorization-Management-Program.pdf>) |
| P24-07 | [Verify the limits of inherited cloud responsibilities](../../knowledge/packs/phase-24/P24-07-inheritance.md) | 08, 48, 55 | [FedRAMP CSP Authorization Playbook November 2025](<https://www.fedramp.gov/resources/documents/CSP_Authorization_Playbook.pdf>) |
| P24-08 | [Resolve the governing CMMC requirement revision](../../knowledge/packs/phase-24/P24-08-cmmc-edition.md) | 08, 01, 05 | [32 CFR § 170.14 CMMC model](<https://www.ecfr.gov/current/title-32/subtitle-A/chapter-I/subchapter-G/part-170/section-170.14>) |
| P24-09 | [Classify CMMC assessment assets and service providers](../../knowledge/packs/phase-24/P24-09-cmmc-assets.md) | 08, 48, 54 | [32 CFR § 170.19 CMMC scoping](<https://www.ecfr.gov/current/title-32/subtitle-A/chapter-I/subchapter-G/part-170/section-170.19>) |
| P24-10 | [Match an installed platform to a DISA STIG release](../../knowledge/packs/phase-24/P24-10-stig-match.md) | 08, 48, 05 | [NIST SP 800-70 Rev. 5 - National Checklist Program](<https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-70r5.pdf>) |
| P24-11 | [Separate SCAP benchmark coverage from manual STIG evidence](../../knowledge/packs/phase-24/P24-11-scap-coverage.md) | 08, 60, 05 | [NIST SP 800-126 Rev. 3 - SCAP 1.3 specification](<https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-126r3.pdf>) |
| P24-12 | [Map revised Section 508 requirements to an ICT deliverable](../../knowledge/packs/phase-24/P24-12-ict-scope.md) | 08, 52, 01 | [US Access Board Revised 508 Standards and 255 Guidelines](<https://www.access-board.gov/ict/>) |
| P24-13 | [Select Section 508 testing baselines by content type](../../knowledge/packs/phase-24/P24-13-ict-tests.md) | 52, 10, 60 | [Section508.gov ICT Testing Baseline Portfolio](<https://www.section508.gov/test/ict-testing-baseline-portfolio/>) |
| P24-14 | [Determine HIPAA party roles before scoping a health application](../../knowledge/packs/phase-24/P24-14-hipaa-roles.md) | 08, 56, 01 | [HHS Covered Entities and Business Associates](<https://www.hhs.gov/hipaa/for-professionals/covered-entities/index.html>) |
| P24-15 | [Trace electronic protected health information into risk analysis](../../knowledge/packs/phase-24/P24-15-ephi-risk.md) | 56, 08, 05 | [HHS Guidance on Risk Analysis Requirements under the HIPAA Security Rule](<https://www.hhs.gov/hipaa/for-professionals/security/guidance/guidance-risk-analysis/index.html>) |
| P24-16 | [Match payment channels to the adopted PCI DSS edition](../../knowledge/packs/phase-24/P24-16-payment-channel.md) | 08, 44, 59 | [PCI SSC Document Library PCI DSS v4.0.1](<https://www.pcisecuritystandards.org/document_library/>) |
| P24-17 | [Check eligibility for a PCI self-assessment pathway](../../knowledge/packs/phase-24/P24-17-saq.md) | 08, 01, 51 | [PCI SSC FAQ 1215 Self-Assessment Questionnaire eligibility](<https://www.pcisecuritystandards.org/faqs/1215/>) |
| P24-18 | [Document patch stewardship for disconnected deployments](../../knowledge/packs/phase-24/P24-18-offline-patches.md) | 48, 55, 08 | [NIST SP 800-40 Rev. 4 Enterprise Patch Management Planning](<https://csrc.nist.gov/pubs/sp/800/40/r4/final>) |
| P24-19 | [Select a sanitization record for retired offline media](../../knowledge/packs/phase-24/P24-19-media-record.md) | 08, 09, 56 | [NIST SP 800-88 Rev. 2 Guidelines for Media Sanitization](<https://csrc.nist.gov/pubs/sp/800/88/r2/final>) |
| P24-20 | [Confirm an applicable cryptographic module validation boundary](../../knowledge/packs/phase-24/P24-20-module-status.md) | 08, 05, 48 | [NIST CMVP Validated Modules](<https://csrc.nist.gov/projects/cryptographic-module-validation-program/validated-modules>) |

## Phase 25 · Advanced legacy modernization

[Pack guide](../../knowledge/packs/phase-25/README.md) · Version 1.0.1 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P25-01 | [Map COBOL implied-decimal arithmetic to Java BigDecimal](../../knowledge/packs/phase-25/P25-01-cobol-java-decimal.md) | 63, 26, 46 | [Oracle JDK 21 • BigDecimal](<https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/math/BigDecimal.html>) |
| P25-02 | [Decode COBOL EBCDIC text in a C# importer](../../knowledge/packs/phase-25/P25-02-ebcdic-csharp-import.md) | 63, 27, 47 | [Microsoft • Encoding.RegisterProvider](<https://learn.microsoft.com/en-us/dotnet/api/system.text.encoding.registerprovider>) |
| P25-03 | [Preserve COBOL midpoint rounding in C# decimal rules](../../knowledge/packs/phase-25/P25-03-cobol-csharp-midpoints.md) | 63, 27, 46 | [Microsoft • Math.Round](<https://learn.microsoft.com/en-us/dotnet/api/system.math.round>) |
| P25-04 | [Reproduce mainframe record collation in a Java comparator](../../knowledge/packs/phase-25/P25-04-mainframe-java-collation.md) | 63, 26, 70 | [Oracle JDK 21 • Comparator](<https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/Comparator.html>) |
| P25-05 | [Stabilize a Fortran kernel behind a C interface](../../knowledge/packs/phase-25/P25-05-fortran-c-boundary.md) | 64, 20, 46 | [GNU Fortran • Interoperability with C](<https://gcc.gnu.org/onlinedocs/gfortran/Interoperability-with-C.html>) |
| P25-06 | [Read sequential Fortran binary files in Python](../../knowledge/packs/phase-25/P25-06-fortran-record-markers.md) | 64, 14, 47 | [GNU Fortran • Unformatted sequential records](<https://gcc.gnu.org/onlinedocs/gfortran/File-format-of-unformatted-sequential-files.html>) |
| P25-07 | [Qualify a NumPy replacement for a Fortran solver](../../knowledge/packs/phase-25/P25-07-numpy-fortran-solver.md) | 64, 14, 10 | [NumPy • allclose](<https://numpy.org/doc/stable/reference/generated/numpy.allclose.html>) |
| P25-08 | [Preserve VB6 database Null semantics in .NET forms](../../knowledge/packs/phase-25/P25-08-vb6-dbnull-forms.md) | 65, 27, 46 | [Microsoft • Information.IsDBNull](<https://learn.microsoft.com/en-us/dotnet/api/microsoft.visualbasic.information.isdbnull>) |
| P25-09 | [Rebuild VB6 validation order in Windows Forms](../../knowledge/packs/phase-25/P25-09-vb6-winforms-validation.md) | 65, 27, 42 | [Microsoft • Windows Forms event order](<https://learn.microsoft.com/en-us/dotnet/desktop/winforms/order-of-events-in-windows-forms>) |
| P25-10 | [Port Delphi Win32 component handles to Win64](../../knowledge/packs/phase-25/P25-10-delphi-win64-handles.md) | 66, 48, 46 | [Embarcadero • Delphi 64-bit conversion](<https://docwiki.embarcadero.com/RADStudio/Athens/en/Converting_32-bit_Delphi_Applications_to_64-bit_Windows>) |
| P25-11 | [Preserve Delphi ANSI plugin boundaries after Unicode conversion](../../knowledge/packs/phase-25/P25-11-delphi-ansi-plugin.md) | 66, 46, 53 | [Embarcadero • Unicode in RAD Studio](<https://docwiki.embarcadero.com/RADStudio/Athens/en/Unicode_in_RAD_Studio>) |
| P25-12 | [Translate a mainframe commit interval into Spring Batch chunks](../../knowledge/packs/phase-25/P25-12-spring-batch-restart.md) | 70, 26, 47 | [Spring Batch • Chunk-oriented processing](<https://docs.spring.io/spring-batch/reference/step/chunk-oriented-processing.html>) |
| P25-13 | [Map JCL return code branches to Spring Batch transitions](../../knowledge/packs/phase-25/P25-13-jcl-spring-transitions.md) | 70, 26, 46 | [Spring Batch • Controlling step flow](<https://docs.spring.io/spring-batch/reference/step/controlling-flow.html>) |
| P25-14 | [Replace a Windows service host with Linux systemd](../../knowledge/packs/phase-25/P25-14-dotnet-systemd-worker.md) | 48, 27, 55 | [Microsoft • UseSystemd](<https://learn.microsoft.com/en-us/dotnet/api/microsoft.extensions.hosting.systemdhostbuilderextensions.usesystemd>) |
| P25-15 | [Resolve Windows configuration paths in a Linux .NET port](../../knowledge/packs/phase-25/P25-15-dotnet-linux-paths.md) | 27, 48, 46 | [Microsoft • Unix path handling in .NET 8](<https://learn.microsoft.com/en-us/dotnet/core/compatibility/core-libraries/8.0/file-path-backslash>) |
| P25-16 | [Move Windows document access to a sandboxed macOS app](../../knowledge/packs/phase-25/P25-16-macos-document-access.md) | 48, 46, 42 | [Apple • Accessing files from the macOS App Sandbox](<https://developer.apple.com/tutorials/data/documentation/security/accessing-files-from-the-macos-app-sandbox.md>) |
| P25-17 | [Port VBA Currency fields to a fixed-point ledger](../../knowledge/packs/phase-25/P25-17-vba-currency-fixed.md) | 65, 45, 47 | [Microsoft VBA Currency data type](<https://learn.microsoft.com/en-us/office/vba/language/reference/user-interface-help/currency-data-type>) |
| P25-18 | [Move a desktop background export to Android scheduled work](../../knowledge/packs/phase-25/P25-18-desktop-android-export.md) | 58, 29, 55 | [Android Developers • Task scheduling](<https://developer.android.com/develop/background-work/background-tasks/persistent>) |
| P25-19 | [Translate SQL Server month-boundary counts to PostgreSQL](../../knowledge/packs/phase-25/P25-19-sql-month-boundaries.md) | 45, 47, 46 | [PostgreSQL • Date and time functions](<https://www.postgresql.org/docs/current/functions-datetime.html>) |
| P25-20 | [Preserve Oracle empty-string business rules in PostgreSQL](../../knowledge/packs/phase-25/P25-20-oracle-postgres-empty.md) | 45, 47, 10 | [PostgreSQL • Conditional expressions](<https://www.postgresql.org/docs/current/functions-conditional.html>) |

## Phase 26 · Cloud, infrastructure and networking

[Pack guide](../../knowledge/packs/phase-26/README.md) · Version 1.0.0 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P26-01 | [Choose deployment stamps for isolated enterprise sites](../../knowledge/packs/phase-26/P26-01-deployment-stamps.md) | 44, 48, 55 | [Azure Architecture Center • Deployment Stamps](<https://learn.microsoft.com/en-us/azure/architecture/patterns/deployment-stamp>) |
| P26-02 | [Document hub and spoke traffic paths](../../knowledge/packs/phase-26/P26-02-hub-spoke-paths.md) | 54, 48, 05 | [Azure Architecture Center • Hub-spoke topology](<https://learn.microsoft.com/en-us/azure/architecture/networking/architecture/hub-spoke>) |
| P26-03 | [Verify Kubernetes namespace segmentation](../../knowledge/packs/phase-26/P26-03-namespace-segmentation.md) | 54, 05, 48 | [Kubernetes • Network Policies](<https://kubernetes.io/docs/concepts/services-networking/network-policies/>) |
| P26-04 | [Diagnose cluster DNS and headless service lookup](../../knowledge/packs/phase-26/P26-04-headless-dns.md) | 54, 48, 55 | [Kubernetes • DNS for Services and Pods](<https://kubernetes.io/docs/concepts/services-networking/dns-pod-service/>) |
| P26-05 | [Remove terminating endpoints from service discovery](../../knowledge/packs/phase-26/P26-05-endpoint-retirement.md) | 54, 55, 59 | [Kubernetes • EndpointSlices](<https://kubernetes.io/docs/concepts/services-networking/endpoint-slices/>) |
| P26-06 | [Select local or cluster-wide traffic routing](../../knowledge/packs/phase-26/P26-06-traffic-locality.md) | 54, 48, 49 | [Kubernetes • Service](<https://kubernetes.io/docs/concepts/services-networking/service/>) |
| P26-07 | [Assign gateway listener and route ownership](../../knowledge/packs/phase-26/P26-07-gateway-ownership.md) | 54, 48, 44 | [Kubernetes • Gateway API](<https://kubernetes.io/docs/concepts/services-networking/gateway/>) |
| P26-08 | [Spread replicas across independent failure domains](../../knowledge/packs/phase-26/P26-08-topology-skew.md) | 48, 55, 49 | [Kubernetes • Pod topology spread constraints](<https://kubernetes.io/docs/concepts/scheduling-eviction/topology-spread-constraints/>) |
| P26-09 | [Plan maintenance around a disruption budget](../../knowledge/packs/phase-26/P26-09-disruption-budget.md) | 55, 48, 11 | [Kubernetes • Pod disruption budgets](<https://kubernetes.io/docs/tasks/run-application/configure-pdb/>) |
| P26-10 | [Choose stacked or external control-plane storage](../../knowledge/packs/phase-26/P26-10-etcd-placement.md) | 44, 48, 55 | [Kubernetes • High availability topology](<https://kubernetes.io/docs/setup/production-environment/tools/kubeadm/ha-topology/>) |
| P26-11 | [Bind persistent storage in the correct zone](../../knowledge/packs/phase-26/P26-11-volume-binding.md) | 48, 45, 55 | [Kubernetes • Storage Classes](<https://kubernetes.io/docs/concepts/storage/storage-classes/>) |
| P26-12 | [Map a private cloud onto routed provider segments](../../knowledge/packs/phase-26/P26-12-routed-segments.md) | 54, 48, 44 | [OpenStack Neutron • Routed provider networks](<https://docs.openstack.org/neutron/latest/admin/config-routed-networks.html>) |
| P26-13 | [Verify a cloud service uses its private endpoint](../../knowledge/packs/phase-26/P26-13-private-endpoint.md) | 54, 05, 48 | [AWS • PrivateLink service access](<https://docs.aws.amazon.com/vpc/latest/privatelink/privatelink-access-aws-services.html>) |
| P26-14 | [Inventory every outbound dependency for disconnected operation](../../knowledge/packs/phase-26/P26-14-disconnected-inventory.md) | 54, 48, 06, 55 | [Azure Local • Disconnected operations](<https://learn.microsoft.com/en-us/azure/azure-local/manage/disconnected-operations-overview>) |
| P26-15 | [Recover an offline worker node with an empty image cache](../../knowledge/packs/phase-26/P26-15-cold-node-images.md) | 11, 48, 55 | [Kubernetes • Container images](<https://kubernetes.io/docs/concepts/containers/images/>) |

## Phase 27 · Advanced UI/UX and graphic design

[Pack guide](../../knowledge/packs/phase-27/README.md) · Version 1.0.0 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P27-01 | [Set readable type measures for dashboard commentary](../../knowledge/packs/phase-27/P27-01-dashboard-type-measure.md) | 42, 52 | [USWDS typography](<https://designsystem.digital.gov/components/typography/>) |
| P27-02 | [Preserve labels when users override text spacing](../../knowledge/packs/phase-27/P27-02-kpi-text-spacing.md) | 52, 42, 10 | [W3C WCAG 2.2 Understanding Text Spacing](<https://www.w3.org/WAI/WCAG22/Understanding/text-spacing.html>) |
| P27-03 | [Test non-text contrast in a multi-series trend chart](../../knowledge/packs/phase-27/P27-03-trend-chart-contrast.md) | 42, 52 | [W3C WCAG 2.2 Understanding Non-text Contrast](<https://www.w3.org/WAI/WCAG22/Understanding/non-text-contrast.html>) |
| P27-04 | [Align visual and programmatic dashboard hierarchy](../../knowledge/packs/phase-27/P27-04-dashboard-heading-outline.md) | 42, 52, 01 | [W3C WAI Headings](<https://www.w3.org/WAI/tutorials/page-structure/headings/>) |
| P27-05 | [Confine horizontal scrolling to the comparison matrix](../../knowledge/packs/phase-27/P27-05-matrix-local-scroll.md) | 42, 52, 48 | [W3C WCAG 2.2 Understanding Reflow](<https://www.w3.org/WAI/WCAG22/Understanding/reflow.html>) |
| P27-06 | [Select operational table density by task accuracy](../../knowledge/packs/phase-27/P27-06-table-density-trials.md) | 42, 01, 52 | [IBM Carbon Design System data table usage](<https://carbondesignsystem.com/components/data-table/usage/>) |
| P27-07 | [Separate grid navigation from cell editing](../../knowledge/packs/phase-27/P27-07-grid-edit-mode.md) | 42, 52, 10 | [W3C ARIA Authoring Practices Grid Pattern](<https://www.w3.org/WAI/ARIA/apg/patterns/grid/>) |
| P27-08 | [Design truthful empty and unavailable panel states](../../knowledge/packs/phase-27/P27-08-empty-panel-states.md) | 42, 01, 10 | [IBM Carbon Design System empty states](<https://carbondesignsystem.com/patterns/empty-states-pattern/>) |
| P27-09 | [Prevent live progress announcements from overwhelming users](../../knowledge/packs/phase-27/P27-09-progress-announcements.md) | 52, 42, 10 | [W3C WCAG 2.2 Understanding Status Messages](<https://www.w3.org/WAI/WCAG22/Understanding/status-messages.html>) |
| P27-10 | [Replace interaction-triggered motion with stable context](../../knowledge/packs/phase-27/P27-10-drilldown-motion.md) | 42, 52, 10 | [W3C WCAG 2.2 Understanding Animation from Interactions](<https://www.w3.org/WAI/WCAG22/Understanding/animation-from-interactions.html>) |
| P27-11 | [Offer a pointer alternative to drag-only ordering](../../knowledge/packs/phase-27/P27-11-ordering-without-drag.md) | 42, 52, 10 | [W3C WCAG 2.2 Understanding Dragging Movements](<https://www.w3.org/WAI/WCAG22/Understanding/dragging-movements.html>) |
| P27-12 | [Audit crowded icon targets and spacing exceptions](../../knowledge/packs/phase-27/P27-12-icon-target-spacing.md) | 52, 42, 58 | [W3C WCAG 2.2 Understanding Target Size Minimum](<https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html>) |
| P27-13 | [Give a complex chart an equivalent textual reading](../../knowledge/packs/phase-27/P27-13-chart-text-equivalent.md) | 42, 52, 51 | [W3C WAI Complex Images](<https://www.w3.org/WAI/tutorials/images/complex/>) |
| P27-14 | [Keep keyboard focus visible under sticky overlays](../../knowledge/packs/phase-27/P27-14-sticky-focus.md) | 52, 42, 48 | [W3C WCAG 2.2 Understanding Focus Not Obscured Minimum](<https://www.w3.org/WAI/WCAG22/Understanding/focus-not-obscured-minimum.html>) |
| P27-15 | [Reduce repeated entry across a multistep review](../../knowledge/packs/phase-27/P27-15-review-data-reuse.md) | 01, 42, 52 | [W3C WCAG 2.2 Understanding Redundant Entry](<https://www.w3.org/WAI/WCAG22/Understanding/redundant-entry.html>) |

## Phase 28 · Advanced game development

[Pack guide](../../knowledge/packs/phase-28/README.md) · Version 1.0.0 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P28-01 | [Generate replayable elevation bands from noise](../../knowledge/packs/phase-28/P28-01-noise-bands.md) | 57, 42, 10 | [Godot FastNoiseLite](<https://docs.godotengine.org/en/stable/classes/class_fastnoiselite.html>) |
| P28-02 | [Derive strategic regions from Voronoi neighbors](../../knowledge/packs/phase-28/P28-02-region-borders.md) | 57, 44 | [Red Blob Games Voronoi maps tutorial](<https://www.redblobgames.com/x/2022-voronoi-maps-tutorial/>) |
| P28-03 | [Choose a least-cost route over mixed terrain](../../knowledge/packs/phase-28/P28-03-weighted-search.md) | 57, 49, 10 | [Red Blob Games A* implementation](<https://www.redblobgames.com/pathfinding/a-star/implementation.html>) |
| P28-04 | [Detect unfair deployment zones with distance fields](../../knowledge/packs/phase-28/P28-04-spawn-distance.md) | 57, 40, 10 | [Red Blob Games Multi-source Breadth First Search](<https://www.redblobgames.com/pathfinding/distance-to-any/>) |
| P28-05 | [Resolve corner ties in tactical line of sight](../../knowledge/packs/phase-28/P28-05-sight-corners.md) | 57, 42, 10 | [Red Blob Games Line drawing on a grid](<https://www.redblobgames.com/grids/line-drawing/>) |
| P28-06 | [Forbid illegal diagonal movement through blocked corners](../../knowledge/packs/phase-28/P28-06-diagonal-policy.md) | 57, 10 | [Godot AStarGrid2D](<https://docs.godotengine.org/en/stable/classes/class_astargrid2d.html>) |
| P28-07 | [Blend terrain boundaries without visual seams](../../knowledge/packs/phase-28/P28-07-shore-mask.md) | 42, 57, 49 | [Godot CanvasItem shaders](<https://docs.godotengine.org/en/stable/tutorials/shaders/shader_reference/canvas_item_shader.html>) |
| P28-08 | [Preserve a fixed world light across camera turns](../../knowledge/packs/phase-28/P28-08-light-direction.md) | 42, 57, 49 | [Godot 2D lights and shadows](<https://docs.godotengine.org/en/stable/tutorials/2d/2d_lights_and_shadows.html>) |
| P28-09 | [Interrupt a combat animation without replaying damage](../../knowledge/packs/phase-28/P28-09-impact-once.md) | 57, 42, 10 | [Godot Using AnimationTree](<https://docs.godotengine.org/en/stable/tutorials/animation/animation_tree.html>) |
| P28-10 | [Diagnose texture atlas bleeding at fractional zoom](../../knowledge/packs/phase-28/P28-10-atlas-bleed.md) | 42, 57, 49 | [Godot AtlasTexture](<https://docs.godotengine.org/en/stable/classes/class_atlastexture.html>) |
| P28-11 | [Bound particle bursts during simultaneous attacks](../../knowledge/packs/phase-28/P28-11-effect-budget.md) | 42, 49, 57 | [Godot 2D particle systems](<https://docs.godotengine.org/en/stable/tutorials/2d/particle_systems_2d.html>) |
| P28-12 | [Schedule reversible adaptive music transitions](../../knowledge/packs/phase-28/P28-12-adaptive-music.md) | 43, 57 | [Godot AudioStreamInteractive](<https://docs.godotengine.org/en/stable/classes/class_audiostreaminteractive.html>) |
| P28-13 | [Measure drift between audio playback and visible impacts](../../knowledge/packs/phase-28/P28-13-audio-drift.md) | 43, 49, 57 | [Godot Sync the gameplay with audio and music](<https://docs.godotengine.org/en/stable/tutorials/audio/sync_with_audio.html>) |
| P28-14 | [Migrate a saved match with stable entity identities](../../knowledge/packs/phase-28/P28-14-save-identities.md) | 57, 46, 41 | [Godot Saving games](<https://docs.godotengine.org/en/stable/tutorials/io/saving_games.html>) |
| P28-15 | [Assign authority for simultaneous multiplayer commands](../../knowledge/packs/phase-28/P28-15-turn-authority.md) | 57, 54, 59 | [Godot High-level multiplayer](<https://docs.godotengine.org/en/stable/tutorials/networking/high_level_multiplayer.html>) |
| P28-16 | [Keep hidden units outside a peer visibility set](../../knowledge/packs/phase-28/P28-16-fog-replication.md) | 57, 54, 10 | [Godot MultiplayerSynchronizer](<https://docs.godotengine.org/en/stable/classes/class_multiplayersynchronizer.html>) |
| P28-17 | [Choose a tactical AI search budget for a visible board](../../knowledge/packs/phase-28/P28-17-tactical-search.md) | 57, 49, 10 | [UC Berkeley CS188 Minimax](<https://inst.eecs.berkeley.edu/~cs188/textbook/games/minimax.html>) |
| P28-18 | [Estimate the effect of tactical modifiers on combat spread](../../knowledge/packs/phase-28/P28-18-combat-spread.md) | 57, 40, 10 | [Python statistics module](<https://docs.python.org/3/library/statistics.html>) |
| P28-19 | [Shape progression thresholds without granting duplicate levels](../../knowledge/packs/phase-28/P28-19-xp-thresholds.md) | 57, 01, 10 | [Godot Curve](<https://docs.godotengine.org/en/stable/classes/class_curve.html>) |
| P28-20 | [Restore generator state at a tactical replay checkpoint](../../knowledge/packs/phase-28/P28-20-replay-state.md) | 57, 41, 10 | [Godot RandomNumberGenerator](<https://docs.godotengine.org/en/stable/classes/class_randomnumbergenerator.html>) |

## Phase 29 · Mobile application development

[Pack guide](../../knowledge/packs/phase-29/README.md) · Version 1.0.1 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P29-01 | [Define Android Back behavior after sign-out](../../knowledge/packs/phase-29/P29-01-android-signout-back.md) | 58, 29 | [Android navigation back stack](<https://developer.android.com/guide/navigation/backstack>) |
| P29-02 | [Unify Flutter deep links and in-app navigation](../../knowledge/packs/phase-29/P29-02-flutter-link-routing.md) | 58, 59 | [Flutter deep linking](<https://docs.flutter.dev/ui/navigation/deep-linking>) |
| P29-03 | [Resolve small or overlapping Android touch targets](../../knowledge/packs/phase-29/P29-03-android-touch-regions.md) | 58, 52, 42 | [Android touch target size](<https://support.google.com/accessibility/android/answer/7101858?hl=en>) |
| P29-04 | [Handle Android permission refusal and revocation](../../knowledge/packs/phase-29/P29-04-android-permission-recovery.md) | 58, 56 | [Android runtime permissions](<https://developer.android.com/training/permissions/requesting>) |
| P29-05 | [Recover iOS audio after a call interrupts playback](../../knowledge/packs/phase-29/P29-05-ios-interruption-intent.md) | 58, 43 | [Apple - Handling audio interruptions](<https://developer.apple.com/documentation/avfaudio/handling-audio-interruptions.md>) |
| P29-06 | [Restore Android state after process recreation](../../knowledge/packs/phase-29/P29-06-android-draft-restore.md) | 58, 29 | [Android saving UI states](<https://developer.android.com/topic/libraries/architecture/saving-states>) |
| P29-07 | [Resolve competing offline edits after reconnecting](../../knowledge/packs/phase-29/P29-07-offline-edit-conflicts.md) | 58, 47, 45 | [Android offline-first data layer](<https://developer.android.com/topic/architecture/data-layer/offline-first>) |
| P29-08 | [Verify Android assistive navigation on device](../../knowledge/packs/phase-29/P29-08-android-assistive-journey.md) | 58, 52 | [Android accessibility testing](<https://developer.android.com/guide/topics/ui/accessibility/testing>) |
| P29-09 | [Constrain background work to protect battery life](../../knowledge/packs/phase-29/P29-09-android-battery-scheduling.md) | 58, 49 | [Android battery scheduling](<https://developer.android.com/develop/background-work/background-tasks/optimize-battery>) |
| P29-10 | [Qualify the Android release artifact on a clean device](../../knowledge/packs/phase-29/P29-10-android-release-validation.md) | 58, 11, 10 | [Android release preparation](<https://developer.android.com/studio/publish/preparing>) |

## Phase 30 · Performance and scalability

[Pack guide](../../knowledge/packs/phase-30/README.md) · Version 1.0.1 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P30-01 | [Define a representative workload before capacity sizing](../../knowledge/packs/phase-30/P30-01-workload-sizing.md) | 49, 01, 10 | [Grafana k6 • Load test types](<https://grafana.com/docs/k6/latest/testing-guides/test-types/>) |
| P30-02 | [Detect gradual resource growth under sustained traffic](../../knowledge/packs/phase-30/P30-02-soak-growth.md) | 49, 55, 10 | [Grafana k6 • Soak testing](<https://grafana.com/docs/k6/latest/testing-guides/test-types/soak-testing/>) |
| P30-03 | [Measure recovery after an abrupt traffic spike](../../knowledge/packs/phase-30/P30-03-burst-recovery.md) | 49, 55, 10 | [Grafana k6 • Spike testing](<https://grafana.com/docs/k6/latest/testing-guides/test-types/spike-testing/>) |
| P30-04 | [Separate slow request classes in latency reports](../../knowledge/packs/phase-30/P30-04-class-percentiles.md) | 49, 59, 10 | [Grafana k6 • Tags and groups](<https://grafana.com/docs/k6/latest/using-k6/tags-and-groups/>) |
| P30-05 | [Measure completed business throughput separately from HTTP traffic](../../knowledge/packs/phase-30/P30-05-business-throughput.md) | 49, 04, 10 | [Grafana k6 • Custom metrics](<https://grafana.com/docs/k6/latest/using-k6/metrics/create-custom-metrics/>) |
| P30-06 | [Identify Python CPU hotspots with deterministic profiling](../../knowledge/packs/phase-30/P30-06-python-cpu.md) | 14, 49 | [Python • Profiling](<https://docs.python.org/3/library/profile.html>) |
| P30-07 | [Locate retained Python allocations between requests](../../knowledge/packs/phase-30/P30-07-python-retention.md) | 14, 49, 55 | [Python • tracemalloc](<https://docs.python.org/3/library/tracemalloc.html>) |
| P30-08 | [Distinguish Node event loop delay from remote latency](../../knowledge/packs/phase-30/P30-08-node-event-loop.md) | 15, 49, 55 | [Node.js • Performance measurement APIs](<https://nodejs.org/api/perf_hooks.html>) |
| P30-09 | [Validate a Go CPU profile against an end-to-end benchmark](../../knowledge/packs/phase-30/P30-09-go-cpu-profile.md) | 36, 49, 10 | [Go • Profiling with pprof](<https://go.dev/blog/pprof>) |
| P30-10 | [Set an I/O budget for storage-sensitive workloads](../../knowledge/packs/phase-30/P30-10-storage-io-budget.md) | 09, 49, 55 | [fio • Flexible I/O tester](<https://fio.readthedocs.io/en/latest/fio_doc.html>) |
| P30-11 | [Measure the effect of Redis pipeline depth](../../knowledge/packs/phase-30/P30-11-redis-pipeline-depth.md) | 49, 45, 55 | [Redis benchmark](<https://redis.io/docs/latest/operate/oss_and_stack/management/optimization/benchmarks/>) |
| P30-12 | [Bound Redis pipeline batches by latency and memory](../../knowledge/packs/phase-30/P30-12-redis-reply-memory.md) | 45, 49, 59 | [Redis • Pipelining](<https://redis.io/docs/latest/develop/using-commands/pipelining/>) |
| P30-13 | [Reduce horizontal scaling oscillation](../../knowledge/packs/phase-30/P30-13-hpa-stabilization.md) | 49, 48, 55 | [Kubernetes • Horizontal Pod Autoscaling](<https://kubernetes.io/docs/tasks/run-application/horizontal-pod-autoscale/>) |
| P30-14 | [Scale RabbitMQ workers using queue demand](../../knowledge/packs/phase-30/P30-14-rabbitmq-work-duration.md) | 49, 55, 48 | [KEDA • RabbitMQ Queue scaler 2.18](<https://keda.sh/docs/2.18/scalers/rabbitmq-queue/>) |
| P30-15 | [Quantify the cost of prewarmed compute capacity](../../knowledge/packs/phase-30/P30-15-warm-pool-cost.md) | 04, 49, 48 | [AWS • EC2 Auto Scaling warm pools](<https://docs.aws.amazon.com/autoscaling/ec2/userguide/ec2-auto-scaling-warm-pools.html>) |

## Phase 31 · Advanced AI agent orchestration

[Pack guide](../../knowledge/packs/phase-31/README.md) · Version 1.0.1 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P31-01 | [Choose when the router must abstain](../../knowledge/packs/phase-31/P31-01-router-abstention.md) | 03, 02, 60 | [Anthropic • Building effective agents](<https://www.anthropic.com/engineering/building-effective-agents>) |
| P31-02 | [Choose between specialist advice and transferring task ownership](../../knowledge/packs/phase-31/P31-02-advice-or-transfer.md) | 02, 44, 03 | [OpenAI Agents SDK • Agent orchestration](<https://openai.github.io/openai-agents-python/multi_agent/>) |
| P31-03 | [Filter conversation history at the receiving role boundary](../../knowledge/packs/phase-31/P31-03-history-filter.md) | 01, 05, 56 | [OpenAI Agents SDK • Handoffs](<https://openai.github.io/openai-agents-python/handoffs/>) |
| P31-04 | [Prevent a child run from resetting the delegation turn allowance](../../knowledge/packs/phase-31/P31-04-nested-turns.md) | 03, 04, 41 | [OpenAI Agents SDK • Running agents](<https://openai.github.io/openai-agents-python/running_agents/>) |
| P31-05 | [Revalidate a pending tool operation after human review](../../knowledge/packs/phase-31/P31-05-tool-reapproval.md) | 05, 08, 60 | [OpenAI Agents SDK • Human-in-the-loop](<https://openai.github.io/openai-agents-python/human_in_the_loop/>) |
| P31-06 | [Respond to a tool catalog change during a mission](../../knowledge/packs/phase-31/P31-06-catalog-change.md) | 03, 05, 59 | [Model Context Protocol • Tools 2025-11-25](<https://modelcontextprotocol.io/specification/2025-11-25/server/tools>) |
| P31-07 | [Correlate human replies to concurrent paused tasks](../../knowledge/packs/phase-31/P31-07-interrupt-replies.md) | 01, 03, 41 | [LangGraph • Interrupts](<https://docs.langchain.com/oss/python/langgraph/interrupts>) |
| P31-08 | [Test what long-running agent compaction must preserve](../../knowledge/packs/phase-31/P31-08-compaction-score.md) | 06, 46, 60 | [Anthropic • Effective context engineering for AI agents](<https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents>) |
| P31-09 | [Calibrate model graders against independent reviewers](../../knowledge/packs/phase-31/P31-09-grader-calibration.md) | 10, 41, 60 | [Anthropic • Demystifying evals for AI agents](<https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents>) |
| P31-10 | [Route a failed repair to the role that can resolve it](../../knowledge/packs/phase-31/P31-10-repair-owner.md) | 03, 39, 41 | [LangGraph • Thinking in the Graph API](<https://docs.langchain.com/oss/python/langgraph/thinking-in-langgraph>) |

## Phase 32 · Product management and business analysis

[Pack guide](../../knowledge/packs/phase-32/README.md) · Version 1.0.1 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P32-01 | [Map stakeholder influence and conflicting decision rights](../../knowledge/packs/phase-32/P32-01-stakeholder-rights.md) | 01, 02, 46 | [Association for Project Management • Stakeholder engagement](<https://www.apm.org.uk/resources/find-a-resource/stakeholder-engagement/>) |
| P32-02 | [Map the current business process across departments](../../knowledge/packs/phase-32/P32-02-order-swimlanes.md) | 01, 42, 46 | [OMG • Business Process Model and Notation](<https://www.omg.org/bpmn/>) |
| P32-03 | [Test a business decision table for missing and overlapping rules](../../knowledge/packs/phase-32/P32-03-eligibility-hits.md) | 01, 44, 10 | [OMG • Decision Model and Notation](<https://www.omg.org/dmn/>) |
| P32-04 | [Compare retaining, improving and replacing a legacy service](../../knowledge/packs/phase-32/P32-04-service-options.md) | 01, 02, 04 | [HM Treasury • The Green Book](<https://www.gov.uk/government/publications/the-green-book-appraisal-and-evaluation-in-central-government>) |
| P32-05 | [Stress-test a product priority score against uncertain demand](../../knowledge/packs/phase-32/P32-05-priority-sensitivity.md) | 01, 02, 04 | [Intercom • RICE prioritization](<https://www.intercom.com/blog/rice-simple-prioritization-for-product-managers/>) |
| P32-06 | [Separate minimum usable scope from negotiable commitments](../../knowledge/packs/phase-32/P32-06-scope-floor.md) | 01, 02, 10 | [Agile Business Consortium • MoSCoW prioritisation](<https://www.agilebusiness.org/dsdm-project-framework/moscow-prioritisation.html>) |
| P32-07 | [Resolve a schedule conflict between roadmap teams](../../knowledge/packs/phase-32/P32-07-schedule-conflict.md) | 02, 44, 59 | [Microsoft Learn • Track dependencies in Delivery Plans](<https://learn.microsoft.com/en-us/azure/devops/boards/plans/track-dependencies?view=azure-devops>) |
| P32-08 | [Control a requirement change after SOW approval](../../knowledge/packs/phase-32/P32-08-sow-change.md) | 01, 02, 07 | [NASA • Requirements management](<https://www.nasa.gov/reference/6-2-requirements-management/>) |
| P32-09 | [Distinguish product impact from a coincident trend](../../knowledge/packs/phase-32/P32-09-rollout-impact.md) | 01, 02, 60 | [HM Treasury • The Magenta Book](<https://www.gov.uk/government/publications/the-magenta-book>) |
| P32-10 | [Define completion when a business transaction spans sessions](../../knowledge/packs/phase-32/P32-10-transaction-completion.md) | 01, 42, 49 | [GOV.UK • Measuring completion rate](<https://www.gov.uk/service-manual/measuring-success/measuring-completion-rate>) |

## Phase 33 · Enterprise software documentation

[Pack guide](../../knowledge/packs/phase-33/README.md) · Version 1.0.0 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P33-01 | [Build an evaluator path from the repository front page](../../knowledge/packs/phase-33/P33-01-evaluator-readme.md) | 51, 01, 02 | [GitHub Docs • About the repository README](<https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-readmes>) |
| P33-02 | [Distinguish source archives from supported release artifacts](../../knowledge/packs/phase-33/P33-02-release-download-matrix.md) | 51, 07, 11 | [GitHub Docs • About releases](<https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases>) |
| P33-03 | [Write an installation prerequisite decision tree for Windows](../../knowledge/packs/phase-33/P33-03-windows-prerequisites.md) | 51, 48, 09 | [Docker Docs • Install Docker Desktop on Windows](<https://docs.docker.com/desktop/setup/install/windows-install/>) |
| P33-04 | [Publish a configuration precedence reference](../../knowledge/packs/phase-33/P33-04-compose-config-precedence.md) | 51, 48, 11 | [Docker Docs • Environment variable precedence in Compose](<https://docs.docker.com/compose/how-tos/environment-variables/envvars-precedence/>) |
| P33-05 | [Trace an integration guide to versioned API operations](../../knowledge/packs/phase-33/P33-05-openapi-tutorial.md) | 51, 59, 44 | [OpenAPI Initiative • OpenAPI 3.1.1](<https://spec.openapis.org/oas/v3.1.1.html>) |
| P33-06 | [Keep executable documentation examples synchronized with the release](../../knowledge/packs/phase-33/P33-06-release-doctests.md) | 51, 10, 14 | [Sphinx • Testing snippets with doctest](<https://www.sphinx-doc.org/en/master/usage/extensions/doctest.html>) |
| P33-07 | [Publish an API removal and migration crosswalk](../../knowledge/packs/phase-33/P33-07-pdb-selector-migration.md) | 51, 46, 48 | [Kubernetes • Deprecated API migration guide](<https://kubernetes.io/docs/reference/using-api/deprecation-guide/>) |
| P33-08 | [Document the difference between startup and service readiness](../../knowledge/packs/phase-33/P33-08-compose-readiness.md) | 51, 55, 11 | [Docker Docs • Startup and shutdown order in Compose](<https://docs.docker.com/compose/how-tos/startup-order/>) |
| P33-09 | [Audit handbook links and exceptions before distribution](../../knowledge/packs/phase-33/P33-09-handbook-link-audit.md) | 51, 10, 07 | [Sphinx • Builders and link checking](<https://www.sphinx-doc.org/en/master/usage/builders/index.html>) |
| P33-10 | [Keep supported documentation versions discoverable after handover](../../knowledge/packs/phase-33/P33-10-docs-version-routing.md) | 51, 07, 55 | [Read the Docs • Versions](<https://docs.readthedocs.com/platform/stable/versions.html>) |
