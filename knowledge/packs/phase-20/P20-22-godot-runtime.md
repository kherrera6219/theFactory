# P20-22 · Load external images into a Godot runtime

**Suggested agent IDs** 57, 48

**Deliverable** Implementation pattern for Godot runtime file loading

## Quick guidance

For Godot 4, distinguish resources imported with the project from external image files supplied after export. Use a runtime image decoder for an approved external file and construct the display texture only after successful decoding.

## Implementation pattern

Distinguish Godot 4 runtime images from imported project assets and verify invalid input leaves the previous texture intact.

| Review point | Expected behavior and failure mode |
|---|---|
| Preconditions and implementation | Identify the actual location, supported format and size policy. For bundled content, verify the resource is included in the export. For external content, check the target platform permits reading that location and validate the decoder result. |
| Counterexample | Treating every new file as an editor-imported resource relies on unavailable import metadata. Replacing the displayed texture before decoding succeeds can leave a blank scene. |

## Worked example

An operator selects a new scenario emblem. A valid image produces a replacement texture. A malformed file leaves the original emblem visible and produces a useful error.

## Acceptance check

Run the exported application against a bundled default, a valid external image and invalid input. Verify the default remains available without the editor or network.

## Reference

[Godot runtime file loading](https://docs.godotengine.org/en/stable/tutorials/io/runtime_file_loading_and_saving.html)

Original theFactory guidance prepared 2026-12-21. Verify version applicability using the [pack guide](README.md) before adoption.
