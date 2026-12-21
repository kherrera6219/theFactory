# P25-11 · Preserve Delphi ANSI plugin boundaries after Unicode conversion

**Suggested agent IDs** 66, 46, 53

**Deliverable** ANSI adapter interface record and byte-capacity boundary tests

## Quick guidance

Keep a Delphi Unicode application compatible with an ANSI plugin through an explicit encoding adapter. Verify byte capacity, null termination, unsupported characters and buffer lifetime.

## Implementation pattern

Use this adapter only after confirming the binary interface, code page, buffer ownership and length units with the plugin owner. Keep text as Unicode inside the application. At the boundary, encode strictly into a temporary byte array, reject embedded nulls for terminated fields and reserve space for the final zero. Retain storage throughout the documented call lifetime.

## Worked example

A synchronous Windows-1252 plugin accepts a six-byte product label including its terminator. The label café! consumes five encoded bytes and fits. Adding a second exclamation mark must fail before calling the plugin. A Japanese character also fails because this contract disallows replacement characters.

## Acceptance check

Capture bytes received by a test plugin and compare them with the old application's output. Check a guard byte after the buffer. Reject a direct PChar cast or a plugin that retains the temporary pointer after return.

## Reference

[Embarcadero • Unicode in RAD Studio](https://docwiki.embarcadero.com/RADStudio/Athens/en/Unicode_in_RAD_Studio)
