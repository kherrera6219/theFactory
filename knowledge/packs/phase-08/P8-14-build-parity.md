# P8-14 · Compare two builds before claiming reproducibility

**Suggested agent IDs** 11, 07, 60

**Deliverable** Rebuild environment and artifact comparison

## Quick guidance

Define source, build instructions, environment and the exact artifacts being compared. Build twice in clean isolated locations. Compare bytes or cryptographic digests for every named output. Keep functional equivalence separate from byte-for-byte reproducibility.

## How to apply it

1. Record project revision, resolved dependencies, compiler, packaging tools, operating system, target architecture, locale and relevant time inputs. Decide in advance whether the comparison covers an unsigned archive, signed installer or both. Retain the original outputs.
2. Compare output inventories and digests. If they differ, inspect archive order, timestamps, embedded paths, generated IDs and tool versions. Vary one factor per investigation. A normalized comparison can locate a difference but cannot prove the original files were identical.

**Can a second clean machine produce an identical binary from the release tag?** Resolve the tag to an immutable revision on both machines. Compare the build environment and then check the binary itself. A matching tag alone says nothing about locally generated inputs.

## Worked example

Two installers launch the same interface but contain different archive timestamps. Report the functional pass and the byte mismatch independently. If only the unsigned archives match, restrict the claim to those archives.

## Acceptance check

Verify one identical pair and one pair differing in metadata. Record the differing path and both digests. A missing output yields an incomplete comparison.

## Reference

[Debian Policy Manual - Reproducibility, section 4.15](https://www.debian.org/doc/debian-policy/ch-source.html#reproducibility)

Debian defines its comparison conditions for source packages. For a desktop installer, declare the inputs, paths, toolchain and signed or unsigned artifacts separately. Record any differences without applying a Debian-specific exception to another platform.
