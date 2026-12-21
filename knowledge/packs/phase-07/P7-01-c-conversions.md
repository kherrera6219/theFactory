# P7-01 · Validate C integer conversions and object lifetime

**Suggested agent IDs** 20, 19

**Deliverable** Conversion and lifetime review table

## Quick guidance

For C, pin the language standard, compiler, target ABI and integer widths. Check sign, range and multiplication before converting a length to size_t or calculating allocation bytes. Document ownership and the lifetime of every returned pointer.

## How to apply it

Inventory conversion sites at external input, indexing and API boundaries. Validate the original signed value before casting. For nonzero element size, compare the count to SIZE_MAX divided by element size before multiplication. Define a zero-length policy. Keep borrowed pointers within the owning object’s lifetime.

## Worked example

An input counter uses -1 for absent. Converting it to an unsigned size before testing changes the meaning. Handle absence first and reject counts beyond the application limit without attempting allocation.

## Acceptance check

Check -1, zero, one, the maximum accepted count and the next count using arithmetic-only fixtures. Verify error paths release owned resources exactly once. Record differences between supported data models.

## References

- [C • cppreference](https://en.cppreference.com/w/c.html)
- [Focused reference](https://en.cppreference.com/w/c/language/conversion.html)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
