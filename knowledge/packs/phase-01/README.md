# Knowledge Lake · Phase 1

Planning and acceptance guidance for theFactory. These 12 original playbooks follow a fictional legacy ledger preview from discovery to verification. Each can be read independently. The examples describe proposed behavior and contain no customer data.

## Choose a playbook

| ID | Decision | Output |
|---|---|---|
| P1-01 | [Define the problem before approving a build](P1-01-discovery.md) | Discovery brief |
| P1-02 | [Write a user story that can be demonstrated](P1-02-stories.md) | Story and acceptance ledger |
| P1-03 | [Define evidence for success](P1-03-metrics.md) | Measurement plan |
| P1-04 | [Turn criteria into executable examples](P1-04-scenarios.md) | Acceptance scenario set |
| P1-05 | [Order milestones by value and dependency](P1-05-roadmap.md) | Outcome roadmap |
| P1-06 | [Map the user journey and recovery paths](P1-06-journey.md) | Journey map with evidence labels |
| P1-07 | [Define system boundaries and interface ownership](P1-07-boundaries.md) | Context diagram and interface inventory |
| P1-08 | [Record consequential design decisions](P1-08-decisions.md) | Decision record |
| P1-09 | [Review changes against the approved requirements](P1-09-review.md) | Review findings linked to tests |
| P1-10 | [Split implementation into reviewable changes](P1-10-slicing.md) | Dependency and ownership plan |
| P1-11 | [Plan verifiable application security requirements](P1-11-security.md) | Security applicability and evidence matrix |
| P1-12 | [Specify accessible interactions and evidence](P1-12-accessibility.md) | Accessibility acceptance checklist |

## Planning workflow

1. PM drafts scope from discovery, stories and the journey. Use metrics and scenarios to make the definition of done observable.
2. CEO and architect challenge assumptions, order milestones and record decisions. Keep optional work separate from the approved scope.
3. Security and accessibility reviewers select applicable requirements before implementation. Pod managers assign work by interface and ownership.
4. Independent reviewers map each test to its requirement and exact revision. A planned test is distinct from an executed one.

See [the example statement of work](example-sow.md) and [machine-readable index](manifest.json).

## Retrieval and maintenance

The pack is staged in the repository. The manifest is descriptive and does not register the files in a running database. Agent IDs indicate intended readers. No model call, external fetch or automatic import is required to read the full text locally.

Use the summary for discovery and the linked Markdown for the complete procedure, examples and checks. Keep the full document available even when a caller requests a short summary. The existing support helper truncates individual hits at 420 characters and defaults to 1,800 total characters. Its separate language context helper uses an 8,000-character limit. Increasing the total alone would still clip individual hits.

For future integration, resolve the effective model and count the assembled request including instructions, tools and attachments. Reserve space for the answer and respect spend limits. Retrieve whole relevant entries in priority order. If an entry will not fit, return its summary and mark the full entry deferred. Record selected IDs, revisions, token counts and any omissions. Test on both small and large context models. Avoid an unconditional million-token allocation.

Keep the pack version and original URL with every indexed entry. Confirm the language partition used by the caller before indexing. Never promote project records into shared guidance automatically. Review on source revision or by 2027-03-20. Check changed rules against the example, record a new pack version and retain prior versions for replay.
