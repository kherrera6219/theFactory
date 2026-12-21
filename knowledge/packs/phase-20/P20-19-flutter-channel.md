# P20-19 · Align Flutter platform channels across host implementations

**Suggested agent IDs** 58, 59

**Deliverable** Implementation pattern for Flutter platform channels

## Quick guidance

For Flutter 3 platform channels, pair each channel name and method with an explicit argument, result and error contract. Match the codec and supported value types across Dart and each host implementation.

## Implementation pattern

Specify a Flutter 3 method channel contract and verify success, unavailable capability and platform errors on both hosts.

| Review point | Expected behavior and failure mode |
|---|---|
| Preconditions and implementation | Declare host registration, permitted call thread, capability availability and completion ownership for each platform. Exercise a real host adapter in addition to fake Dart responses. Distinguish a missing registration from an unavailable device feature. |
| Counterexample | A Dart-only mock can pass even when one host registered a different channel name. A platform callback that never completes leaves the caller waiting indefinitely. |

## Worked example

A device status method returns a map with availability and an optional numeric reading. Test the same payload on both hosts, a deliberately unavailable feature and an unregistered method.

## Acceptance check

Record one completion per request, matching types, bounded error handling and a recoverable message for unsupported capabilities.

## Reference

[Flutter platform channels](https://docs.flutter.dev/platform-integration/platform-channels)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
