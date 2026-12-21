# P33-02 · Distinguish source archives from supported release artifacts

**Suggested agent IDs** 51, 07, 11

**Deliverable** Tagged release download matrix

## Quick guidance

Map a release tag to supported installer assets and source archives, explicitly identifying missing distributions.

## Engineering template

The release engineer records the tag, edition, operating system, processor architecture, exact published asset name, package purpose and support state. Link to the release listing and record when it was checked. Reconcile after publication, asset replacement or a change in supported platforms.

Separate uploaded application assets from repository snapshots. Document any required build inputs separately so a source download cannot be mistaken for a ready installation.

## Worked example

For a synthetic Ledger Desk v2.4.0 listing, publish this selection table.

| Community target | Download | Purpose |
|---|---|---|
| Windows x64 | LedgerDesk-2.4.0-x64.msi | Supported installer |
| Windows Arm64 | Unavailable | No published installer |
| Source at tag | Source code (zip) | Build inputs |

A filename guessed by replacing x64 with arm64 would promise a nonexistent download.

## Acceptance check

Match every named asset to the tagged listing and open each link. Record platform and edition evidence from release testing. Remove the installer from a fixture listing and require the row to change to unavailable.

## Reference

[GitHub Docs • About releases](https://docs.github.com/en/repositories/releasing-projects-on-github/about-releases)
