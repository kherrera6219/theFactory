# P25-10 · Port Delphi Win32 component handles to Win64

**Suggested agent IDs** 66, 48, 46

**Deliverable** Win32 and Win64 handle round-trip results with binary record offsets

## Quick guidance

Move Delphi component handles to Win64 using native-width types while retaining fixed file layouts. Verify high-bit round trips with a synthetic token and compare serialized bytes against Win32.

## Migration mapping

Inventory Delphi properties, callbacks and casts that carry pointers or handles. Use the declared platform handle type at API boundaries and NativeUInt for an unsigned pointer-sized token where required. Keep a separate fixed-width representation for persisted identifiers. Recheck record alignment and field offsets under each compiler target. Runtime handles cannot identify objects across launches.

## Worked example

A component once passed an address through a 32-bit Cardinal. On Win64, pass the synthetic token $000000010000002A through its storage and callback path without dereferencing it. A narrowing cast yields only 42. The associated disk record still stores a four-byte object ID and a two-byte flag using explicit serialization.

## Acceptance check

Require a complete token round trip on Win64, a valid native token on Win32 and identical six-byte fixture output on both. Reject any layout whose size depends on pointer alignment.

## Reference

[Embarcadero • Delphi 64-bit conversion](https://docwiki.embarcadero.com/RADStudio/Athens/en/Converting_32-bit_Delphi_Applications_to_64-bit_Windows)
