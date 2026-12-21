# Knowledge Lake playbooks

See the [V2 production engineering plan](V2_BUILD_PLAN.md), [V1 foundation plan](PLAYBOOK_BUILD_PLAN.md) and [original 96-source checklist](theFactory-Knowledge-Phases.csv). Each phase below links to the source documents used in its manifest.

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Draft
Audience: Maintainers, operators, and AI coding agents

Repository inventory · 2026-12-21 · 124 playbooks across nine draft packs

The [pack directory](../../knowledge/packs/) holds the actual Markdown copies. Each manifest lists the exact files to ingest. Use this catalog to open a playbook or check its publisher. Edit the original in its pack so the documentation and importer share one copy.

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
```

1. Select a pack folder above. Resolve each manifest file relative to that folder. Use the local Markdown body for ingestion. Publisher links are for reference checks. Do not import this catalog, unlisted guides or test fixtures as playbooks.
2. Review the preview and applicable versions before approval. Keep drafts separate from published knowledge. For P4-01, P4-02 and P4-07, verify the full IBM manuals before approving dialect-specific claims.
3. For a release, record the Git commit, pack version, approved digest and publication receipt. Compare the active revision and verify retrieval through the authorized application. See the [ingestion design](../../knowledge/INGESTION_DESIGN.md) and [runtime guide](../KNOWLEDGE_LAKE_AND_EMBEDDINGS.md).
4. For recovery, check out the recorded release in a separate workspace and compare preview digests before restoring approved material. These files cover curated playbooks only. They do not back up live mission lessons, private data, index contents or approvals.

When adding a pack, update the table and links in this catalog and rerun the previews. Keep stable IDs across updates.

## Phase 1 · Planning and acceptance

[Pack guide](../../knowledge/packs/phase-01/README.md) · Version 1.0.0 · Review due 2027-03-20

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

[Pack guide](../../knowledge/packs/phase-04/README.md) · Version 1.0.0 · Review due 2027-03-20

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P4-01 | [Decode COBOL records before translating business rules](../../knowledge/packs/phase-04/P4-01-cobol-layout.md) | 61, 63, 47 | [IBM • Upgrading OS/VS COBOL source](<https://www.ibm.com/docs/en/cobol-zos/6.4.0?topic=programs-upgrading-osvs-cobol-source>) |
| P4-02 | [Recover the z/OS batch job contract](../../knowledge/packs/phase-04/P4-02-jcl-batch.md) | 70, 47, 55 | [IBM • z/OS JCL](<https://www.ibm.com/docs/en/zos-basic-skills?topic=zc-doing-work-zos-how-you-submit-control-monitor-jobs-using-jcl-sdsf>) |
| P4-03 | [Map legacy fields to PostgreSQL without silent changes](../../knowledge/packs/phase-04/P4-03-postgres-types.md) | 45, 47 | [PostgreSQL • Data types](<https://www.postgresql.org/docs/current/datatype.html>) |
| P4-04 | [Reconcile consistent snapshots under concurrent updates](../../knowledge/packs/phase-04/P4-04-postgres-isolation.md) | 45, 47, 10 | [PostgreSQL • Transaction isolation](<https://www.postgresql.org/docs/current/transaction-iso.html>) |
| P4-05 | [Inventory VB6 forms and COM dependencies](../../knowledge/packs/phase-04/P4-05-vb6-inventory.md) | 65, 46, 48 | [Microsoft • VB6 support statement](<https://learn.microsoft.com/en-us/previous-versions/visualstudio/visual-basic-6/visual-basic-6-support-policy>) |
| P4-06 | [Translate legacy values into explicit C# contracts](../../knowledge/packs/phase-04/P4-06-csharp-boundary.md) | 27 | [Microsoft • C# documentation](<https://learn.microsoft.com/en-us/dotnet/csharp/>) |
| P4-07 | [Preserve IBM i RPG keyed record behavior](../../knowledge/packs/phase-04/P4-07-rpg-files.md) | 67, 47 | [IBM i • ILE RPG reference](<https://www.ibm.com/docs/it/ssw_ibm_i_76/pdf/sc092508.pdf>) |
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

[Pack guide](../../knowledge/packs/phase-06/README.md) · Version 1.0.0 · Review due 2027-03-21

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
| P6-16 | [Map Material components to semantic color and type roles](../../knowledge/packs/phase-06/P6-16-material-roles.md) | 42, 58 | [Google • Material Design 3](<https://m3.material.io/>) |
| P6-17 | [Assign Godot match state and scene ownership](../../knowledge/packs/phase-06/P6-17-godot-scenes.md) | 57, 44, 49 | [Godot • Scene organization](<https://docs.godotengine.org/en/stable/tutorials/best_practices/scene_organization.html>) |
| P6-18 | [Keep Godot terrain visuals and collision aligned](../../knowledge/packs/phase-06/P6-18-godot-layers.md) | 57, 42 | [Godot • Using TileMaps](<https://docs.godotengine.org/en/stable/tutorials/2d/using_tilemaps.html>) |
| P6-19 | [Qualify a glTF asset for the target renderer](../../knowledge/packs/phase-06/P6-19-gltf-assets.md) | 42, 57, 49 | [Khronos • glTF](<https://www.khronos.org/gltf/>) |

## Phase 7 · Additional specialist languages

[Pack guide](../../knowledge/packs/phase-07/README.md) · Version 1.0.0 · Review due 2027-03-21

| ID | Local playbook | Suggested agents | Publisher reference |
|---|---|---|---|
| P7-01 | [Validate C integer conversions and object lifetime](../../knowledge/packs/phase-07/P7-01-c-conversions.md) | 20, 19 | [C • cppreference](<https://en.cppreference.com/w/c.html>) |
| P7-02 | [Make C++ resource ownership visible in interfaces](../../knowledge/packs/phase-07/P7-02-cpp-raii.md) | 21, 19 | [C++ Core Guidelines](<https://isocpp.github.io/CppCoreGuidelines/CppCoreGuidelines>) |
| P7-03 | [Design Rust ownership and recoverable errors](../../knowledge/packs/phase-07/P7-03-rust-result.md) | 22 | [Rust • The Rust Book](<https://doc.rust-lang.org/book/>) |
| P7-04 | [Keep Ruby text decoding and I/O failures explicit](../../knowledge/packs/phase-07/P7-04-ruby-encoding.md) | 16 | [Ruby • API docs](<https://docs.ruby-lang.org/en/>) |
| P7-05 | [Control Kotlin nullability and coroutine lifetimes](../../knowledge/packs/phase-07/P7-05-kotlin-coroutines.md) | 29 | [Kotlin • Documentation](<https://kotlinlang.org/docs/home.html>) |
| P7-06 | [Model Scala 3 outcomes with explicit cases](../../knowledge/packs/phase-07/P7-06-scala-types.md) | 28 | [Scala • Scala 3 Book](<https://docs.scala-lang.org/scala3/book/introduction.html>) |
| P7-07 | [Match Zig allocation and cleanup to the pinned release](../../knowledge/packs/phase-07/P7-07-zig-allocators.md) | 23 | [Zig • Language reference](<https://ziglang.org/documentation/>) |
| P7-08 | [Detect silent vector recycling and missingness in R](../../knowledge/packs/phase-07/P7-08-r-recycling.md) | 33 | [R Project • Manuals](<https://cran.r-project.org/manuals.html>) |
| P7-09 | [Check MATLAB shape and precision before arithmetic](../../knowledge/packs/phase-07/P7-09-matlab-shapes.md) | 32 | [MathWorks • MATLAB](<https://www.mathworks.com/help/matlab/>) |
| P7-10 | [Verify Julia dispatch and array axes in a pinned environment](../../knowledge/packs/phase-07/P7-10-julia-dispatch.md) | 34 | [Julia • Manual](<https://docs.julialang.org/en/v1/>) |
| P7-11 | [Preserve Wolfram evaluation order and exact arithmetic](../../knowledge/packs/phase-07/P7-11-wolfram-rules.md) | 35 | [Wolfram Language • Documentation](<https://reference.wolfram.com/language/>) |
| P7-12 | [Pin GHC language extensions and warning behavior](../../knowledge/packs/phase-07/P7-12-ghc-warnings.md) | 37 | [Haskell • GHC user guide](<https://ghc.gitlab.haskell.org/ghc/doc/users_guide/>) |
| P7-13 | [Protect OCaml module boundaries with variant tests](../../knowledge/packs/phase-07/P7-13-ocaml-modules.md) | 38 | [OCaml • Documentation](<https://ocaml.org/docs>) |

## Phase 8 · Production build diagnosis and repair

[Pack guide](../../knowledge/packs/phase-08/README.md) · Version 1.0.0 · Review due 2027-03-21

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
| P8-14 | [Compare two builds before claiming reproducibility](../../knowledge/packs/phase-08/P8-14-build-parity.md) | 11, 07, 60 | [Reproducible Builds • Definitions](<https://reproducible-builds.org/docs/definition/>) |

## Phase 9 · Legacy repository discovery

[Pack guide](../../knowledge/packs/phase-09/README.md) · Version 1.0.0 · Review due 2027-03-21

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
