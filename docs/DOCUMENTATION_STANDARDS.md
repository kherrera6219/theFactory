# Documentation Standards

Document version: 1.0.0
Last updated: 2026-12-21
Status: Canonical  
Audience: Operators, developers, maintainers, and auditors

[Document ID TF-00-001](MASTER_INDEX.md#section-00)

This document defines the documentation standard for theFactory. It is the source of truth for how repository documentation is structured, versioned, reviewed, archived, and kept aligned with the live application.

## Standards Basis

The documentation system follows these primary external references:

- Diataxis: organize docs by user need into tutorials, how-to guides, reference, and explanation.
- Google developer documentation style: prefer timeless, prescriptive, globally readable documentation with clear voice and tone.
- Microsoft Writing Style Guide: use active voice, task-first structure, plain language, and scannable headings/lists.
- Write the Docs guide: treat documentation as code, maintain style guidance, and make contribution/update workflows explicit.
- C4 model: standardize architecture visuals using system context, container, component, deployment, and dynamic views.
- OpenAPI 3.1: make API reference documentation contract-driven rather than prose-only.
- WCAG 2.2: ensure user-facing documentation and examples support accessibility requirements.
- NIST SSDF and OWASP ASVS: keep operational, security, and release documentation tied to verified engineering controls.

## Documentation Model

theFactory uses a Diataxis-aligned information architecture:

- Explanation:
  - architecture, diagrams, data flows, standards, roadmap, release posture
- Reference:
  - API documentation, OpenAPI exports, repository build map, environment variable references
- How-to:
  - operations runbooks, deployment/recovery procedures, contributor workflows, testing guides
- Tutorial / getting started:
  - operator onboarding and first-success user instructions

## Canonical Folder Layout

- `README.md`
  - product entry point and high-level orientation
- `docs/MASTER_INDEX.md`
  - master documentation map
- `docs/user/`
  - tutorials and operator-facing getting-started material
- `docs/api/` and `docs/openapi/`
  - API reference and machine-readable contracts
- `docs/runbooks/`
  - operational procedures and incident guides
- `docs/evidence/`
  - test, audit, and release qualification evidence
- `docs/archive/`
  - superseded historical material retained for traceability

## Required Metadata for Canonical Docs

Every canonical markdown document must include, near the top of the file:

- document title
- document version
- last updated date
- status
- primary audience

Recommended optional metadata:

- owner or owning team
- review cadence
- source-of-truth statement if the document summarizes generated/runtime-derived state

## Scope and Exceptions

- The full metadata header is required for the current-source documentation set under `docs/`, excluding explicitly historical or generated material.
- Root repository documents such as `README.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `SECURITY.md`, and `CODE_OF_CONDUCT.md` follow repository-convention formatting rather than the canonical docs header.
- ADRs under `docs/ADR_*.md`, evidence notes under `docs/evidence/`, archive contents under `docs/archive/`, and generated repository maps under `docs/REPOSITORY_BUILD_MAP_*.md` may use simplified historical or generated metadata.
- When a document is intentionally historical but still kept in the live docs tree, mark `Status` clearly as `Reference` or `Historical reference`.

## Writing Rules

- Prefer active voice and imperative phrasing for tasks.
- Prefer present tense for current behavior and explicit dates for changed behavior.
- Avoid vague future-language unless a roadmap section explicitly marks it as planned.
- Use short sections, flat bullet lists, and copy-pasteable commands.
- Label examples clearly and ensure commands match the current codebase and configuration.
- Treat the reader as a global technical audience: avoid slang, culture-specific idioms, and unnecessary jargon.
- Use inclusive, neutral language.
- Do not document features that do not exist in the codebase or validated runtime.

## Diagram Requirements

The canonical diagram set for a production application must include:

- system context diagram
- container diagram
- deployment diagram
- dynamic/runtime sequence diagram
- trust-boundary or identity/access diagram
- data-flow diagrams for critical paths

For theFactory, the minimum current diagram set is:

- `ARCHITECTURE_DIAGRAMS.md`
- `ARCHITECTURE_DATA_FLOWS.md`

## Controlled editions

[Master index](MASTER_INDEX.md) · [Register](document-register.json) · [Change history](DOCUMENTATION_CHANGELOG.md)

The handbook guides readers. The index catalogs documents. The register controls revisions and assigns a primary reference per topic. Code and dated test evidence determine behavior. A planning document cannot override them.

The register covers tracked Markdown under docs, repository-root Markdown and the ingestion design. The two generated catalog pages inherit their collection release. Individual Knowledge Lake playbooks retain their own pack identifiers and revisions. The catalog links to their [inventory](knowledge/README.md).

Each TF identifier has a two-digit subject and a three-digit serial. Never recycle it. A move keeps its original number even when the subject changes. TF-00-000 identifies the generated index. Keep historical records in section 99 and dated test reports in section 22. Preserve the original evidence and avoid changing files solely to insert a header.

The register is the controlled header for each entry. Its semantic revision is independent of an older date stamp in a source file. The first entry imports content at 1.0.0. Subsequent entries identify the revision they supersede through the previous change for that ID. Git records authors, exact timestamps and diffs. The release manifest records the source commit. Classification “Repository” means the file inherits repository access, without independent clearance for external distribution.

| Field | Rule |
|---|---|
| Document revision | Increment major for incompatible procedures, minor for additional functionality and patch for corrections. |
| Collection release | Use YYYY.MM.DD.N with an increasing daily serial. The application version comes from pyproject.toml. This identifies the collection build. Historical evidence retains its own original scope. |
| Owner and review | The owner names the responsible function. Review active guidance each application release. A missing verification means review is pending. |
| Draft and In Review | Drafts are provisional. In Review designates a candidate for technical verification. A legacy Canonical heading describes topic ownership only. |
| Approved and Published | Require a verification object with reviewer, ISO date, evidence path and the current document sha256. Approval requires human review. Publication additionally requires inclusion in a released snapshot. |
| Deprecated, Superseded and Archived | Mark guidance pending retirement, replaced by a newer guide, or retained for history. Keep the original ID and link its replacement in the text. |

## Maintainer workflow

Run from the repository root with Python 3.11 or later. Review the working tree first. Each update includes all changed controlled sources. Group edits by revision level.

```powershell
git status --short
python scripts/document_control.py update --release 2026.12.21.2 --bump patch --note "Correct the desktop setup checklist"
python scripts/document_control.py check --base HEAD
python scripts/validate_documentation.py
python scripts/validate_documentation_facts.py
```

Use the next available release number. Stage a new file first, then add `--add 05:docs/NEW_GUIDE.md --owner Engineering` to update. Choose the section from the master index. For a move, use git mv and set path and renamed_from in the existing register entry. For moves or metadata-only changes pass `--include` and the ID. Commit source, register, master index and documentation change log together. CI compares history and revision numbers to the target branch on pull requests. Content hashes normalize line endings to LF. Package checksums cover actual archived bytes.

For a review decision, record the reviewer and evidence in the register and use --include for the ID. A revision to approved content reopens review. A passing automated check does not confer approval.

## Release and retrieval

Run `python scripts/document_control.py package dist` from a clean documentation checkout. The command refuses to overwrite an existing snapshot. Preserve earlier ZIPs with their Git revisions. The internal bundle includes tracked docs, supporting knowledge files, historical records, root Markdown, MANIFEST.json and SHA256SUMS. Review the contents before external distribution. Extract into an empty directory and use `sha256sum -c SHA256SUMS` there to check the files. Checksums alone cannot establish origin.

A future Knowledge Lake reader can filter by approval, release, ID and revision. No ingestion or automatic publication occurs during indexing. Missing guidance must remain distinguishable from verified evidence.

## Review and Update Rules

- Code changes that alter behavior, APIs, runtime topology, configuration, or operator workflows must update the relevant docs in the same change set.
- New commands and environment variables must be reflected in `README.md`, relevant runbooks, and onboarding docs.
- Generated artifacts such as the repository build map must be regenerated when the documented tree materially changes.
- Validation results and documentation claims must be tied to evidence under `docs/evidence/` when they affect release readiness.

## Archive Policy

Move documentation into `docs/archive/` when any of the following are true:

- the document is superseded by a canonical stable document
- it is a dated audit, todo list, wireframe log, or temporary planning artifact no longer used as the live source of truth
- it is imported source material such as `.docx`, raw notes, or legacy specification bundles

Archive moves must preserve:

- original filename
- original date where present
- enough path context to understand where the file came from

## Validation Workflow

Validate the current-source documentation set before merge:

```powershell
python scripts/validate_documentation.py
```

Regenerate the repository map when the tree changes:

```powershell
python scripts/generate_build_map.py
```

## Documentation Quality Gate

Before considering a documentation update complete, verify:

- links resolve within the repo
- commands are runnable against the current codebase
- screenshots or diagrams match the current application state
- API docs align with the current OpenAPI exports
- the document appears in `MASTER_INDEX.md`
