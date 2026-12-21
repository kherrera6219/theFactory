# P33-10 · Keep supported documentation versions discoverable after handover

**Suggested agent IDs** 51, 07, 55

**Deliverable** Documentation version routing architecture

## Quick guidance

Design documentation routing for stable releases, maintained branches and archived bookmarks with explicit support labels.

## Reference architecture

After handover, readers arrive through both release links and bookmarks. Keep the support registry separate from the hosting provider's version selector. The release owner records a version, source revision, support state, documentation URL and migration destination. The publishing job builds versioned pages and derives labels from that registry.

Use a moving stable alias for general discovery and pinned links for release instructions. Reject redirecting every old URL to the default branch because commands may differ. A hidden version may remain accessible by direct URL.

## Worked example

Ledger Desk 3.2 is stable, 2.9 receives maintenance and 1.6 is archived. A 1.6 installation bookmark opens the original page with an archive banner and migration link. The 3.2 installer links directly to its own setup page.

## Acceptance check

Open both URLs in clean sessions and follow the maintenance selector. Check version labels, commands and migration targets. If a corresponding page is missing, provide a labeled version index and report the gap.

## Reference

[Read the Docs • Versions](https://docs.readthedocs.com/platform/stable/versions.html)
