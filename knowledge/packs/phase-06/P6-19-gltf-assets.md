# P6-19 · Qualify a glTF asset for the target renderer

**Suggested agent IDs** 42, 57, 49

**Deliverable** 3D asset acceptance sheet

## Quick guidance

Use glTF for a selected 3D pipeline with explicit unit, transform, material and animation expectations. Validate the exported artifact, referenced buffers and textures. Check required extensions against the actual target renderer and record the runtime cost.

## How to apply it

Record export tool version, coordinate conversion, model dimensions and pivot. Inspect materials, texture color handling, normals, skinning and animation clip names. Verify referenced resources in a clean package. A binary container alone does not guarantee self-contained assets.

## Worked example

A unit appears correctly in the editor but floats above its tile after export. Compare the foot pivot, root transform and clip translations against a known reference model. Correct the export rather than adding per-scene offsets.

## Acceptance check

Load offline, inspect the default pose and loop every required clip. Compare reference dimensions, texture presence, contact point and asset budget. Record unsupported extensions explicitly.

## References

- [Khronos • glTF](https://www.khronos.org/gltf/)

Original theFactory guidance prepared 2026-12-21. Verify the applicable platform and version. See the [pack guide](README.md).
