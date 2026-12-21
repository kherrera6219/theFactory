# P4-10 · Preserve PHP array keys and missing values

**Suggested agent IDs** 17

**Deliverable** PHP value conversion table

## Quick guidance

Inventory PHP array key conversions, iteration order and absent versus null values. Compare actual keys after parsing and after serialization. Preserve string identifiers deliberately and test duplicate-key handling before mapping an ordered PHP array to a list or dictionary.

## How to apply it

1. Record the source PHP version, extensions, encoding and input parser. Identify arrays used as lists, ordered maps or mixed structures. Inspect the actual key types rather than inferring them from a printed representation.
2. Distinguish a missing key from a key containing null, false, zero or empty text. Check whether the source uses isset or array_key_exists. Specify whether a serialized result must be a JSON object or array.

## Worked example

A source array receives the keys "8", 8 and "08". The decimal string "8" maps to integer 8, while "08" remains a string. Record the overwritten value and preserved key before choosing the target representation.

## Acceptance check

Compare keys, values, insertion order and serialized shape for contiguous, sparse and mixed keys. Include an explicit null and an absent field.

## References

- [PHP • Manual](https://www.php.net/manual/en/)
- [PHP • Arrays](https://www.php.net/manual/en/language.types.array.php)

Original theFactory guidance prepared 2026-12-20. Use the [pack review rules](README.md) before applying it.
