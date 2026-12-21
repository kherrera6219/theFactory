# Phase 33 · Enterprise software documentation

Draft for review. Examples use synthetic data and illustrative thresholds. Confirm versions, policies and operating constraints for the target deployment.

[Source register](../../../docs/knowledge/v3-sources/phase-33.csv) · [Manifest](manifest.json) · [Retrieval questions](acceptance.json)

## Review exercise

Have a new reviewer start with the evaluation guide, install a tagged release and follow one integration example. Check the version selector and links after a simulated API removal. Record the failing step and the maintainer responsible for retesting it.

## Decisions

- [P33-01 · Build an evaluator path from the repository front page](P33-01-evaluator-readme.md)
- [P33-02 · Distinguish source archives from supported release artifacts](P33-02-release-download-matrix.md)
- [P33-03 · Write an installation prerequisite decision tree for Windows](P33-03-windows-prerequisites.md)
- [P33-04 · Publish a configuration precedence reference](P33-04-compose-config-precedence.md)
- [P33-05 · Trace an integration guide to versioned API operations](P33-05-openapi-tutorial.md)
- [P33-06 · Keep executable documentation examples synchronized with the release](P33-06-release-doctests.md)
- [P33-07 · Publish an API removal and migration crosswalk](P33-07-pdb-selector-migration.md)
- [P33-08 · Document the difference between startup and service readiness](P33-08-compose-readiness.md)
- [P33-09 · Audit handbook links and exceptions before distribution](P33-09-handbook-link-audit.md)
- [P33-10 · Keep supported documentation versions discoverable after handover](P33-10-docs-version-routing.md)
