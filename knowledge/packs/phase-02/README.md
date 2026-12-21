# Phase 2 · Build reliability and recovery

This draft contains 12 independent playbooks. The first eight follow a desktop game through dependency checks, compilation, interaction and packaging. The remaining four cover container builds, exact numeric migration, regression tests and input validation. Examples are synthetic. These are proposed local operating practices based on the linked references.

Only files listed in the [manifest](manifest.json) are ingestion candidates. Keep this index out of the search corpus. The [publication design](../../INGESTION_DESIGN.md) describes the intended workflow. No installation, online fetch or model call is needed to read the pack.

## Retrieval checks

Run each query against this pack as the indicated agent. Expect the linked document in the first three authorized results. Repeat with Phase 1 present. Record rank and revision. A local keyword smoke test does not prove live vector retrieval.

| Expected document | Agent | Test query |
|---|---|---|
| [P2-01 npm v11 • npm ci](P2-01-npm-preflight.md) | 39 | Missing cached npm dependency and package-lock mismatch |
| [P2-02 TypeScript • Project references](P2-02-project-build.md) | 15 | Referenced composite projects declaration outputs |
| [P2-03 TypeScript • Handbook](P2-03-typescript-contracts.md) | 15 | Discriminated union valid zero damage |
| [P2-04 MDN • JavaScript Guide](P2-04-async-state.md) | 15 | Overlapping promises stale request cleanup |
| [P2-05 Phaser • API reference](P2-05-phaser-scenes.md) | 15 | Phaser restart duplicate turn click |
| [P2-06 Vite • Building for production](P2-06-vite-bundle.md) | 15 | Vite production public base and emitted assets |
| [P2-07 Playwright • Best practices](P2-07-playwright-journeys.md) | 10 | Playwright trace on retry and isolated fixtures |
| [P2-08 Electron • Security recommendations](P2-08-electron-boundaries.md) | 48 | Electron preload renderer IPC sender |
| [P2-09 Docker • Build best practices](P2-09-docker-build.md) | 11 | Docker multi-stage runtime image and build context |
| [P2-10 Python • Standard library](P2-10-python-ledger.md) | 14 | Python Decimal signed cents and unsupported precision |
| [P2-11 Hypothesis • Documentation](P2-11-hypothesis-properties.md) | 10 | Hypothesis minimized regression example |
| [P2-12 OWASP • Cheat Sheet Series](P2-12-validation-policy.md) | 05 | Semantic input validation and authorization |

## Walkthrough for a blocked game build

1. Record the workspace revision, runner identity, lockfile digest and first diagnostic. Use P2-01 to distinguish absent dependencies from an incorrect import. Do not spend another source repair call on an unchanged prerequisite.
2. Use P2-02 and P2-03 to verify real declarations and exports. A stub-only check is provisional. Keep a recoverable candidate separate from the accepted revision.
3. Use P2-05 to exercise launch and repeated scene transitions. Verify the produced package using P2-06 and P2-07. Use P2-04 for out-of-order loads and P2-08 for desktop privilege boundaries.
4. Record test results on the final artifact. If a prerequisite remains unavailable, report a blocker, the responsible role and the evidence needed to retry. Do not mark unexecuted checks as passed.

## Walkthrough for a migration

Use the [Phase 1 example SOW](../phase-01/example-sow.md) as a starting point. Its input is integer cents. P2-10 illustrates a separate decimal-text input adapter. Require explicit approval before changing the input format. Test both against an integer-cent oracle with P2-11. Check access and failure behavior with P2-12. Apply P2-09 only when container delivery is in scope.
