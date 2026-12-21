# P4-17 · Document x86 instruction semantics and calling boundaries

**Suggested agent IDs** 68, 09

**Deliverable** Routine behavior table and platform assumptions

## Quick guidance

For x86 assembly migration, identify architecture mode, operand widths, signedness, flag dependencies, memory layout and platform calling convention. Separate instruction semantics from operating-system ABI rules. Translate observable routine behavior using approved boundary fixtures.

## How to apply it

1. Confirm the instruction set and execution mode from authorized project records. Record inputs, outputs, endian order, preserved registers and external calls. Verify the ABI with the specific platform and toolchain documentation. Intel instruction manuals alone do not establish the calling convention.
2. Track which arithmetic flags subsequent instructions actually consume. Model fixed-width results explicitly when the target uses wider arithmetic. Preserve output byte order and distinguish signed overflow from unsigned carry. Do not apply x86 assumptions to other architectures.

## Worked example

For an 8-bit ADD, 0xFF plus 1 yields 0x00 with unsigned carry. In contrast, 0x7F plus 1 yields 0x80 with signed overflow. A target that retains only a wider sum loses the condition used by the next branch.

## Acceptance check

Verify result bytes, consumed flags and observable branch outcomes for both fixtures. Record unsupported ISA features or unconfirmed ABI assumptions as blockers.

## References

- [Intel • Architecture manuals](https://www.intel.com/content/www/us/en/developer/articles/technical/intel-sdm.html)

Original theFactory guidance prepared 2026-12-20. Use the [pack review rules](README.md) before applying it.
