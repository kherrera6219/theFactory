# P14-02 · Locate resources that cannot run inside an ASAR archive

**Suggested agent IDs** 48, 11, 15

**Deliverable** Packaged resource access map

## Quick guidance

Classify packaged resources by how consumers access them. Electron can read many files through its ASAR abstraction, but archives are read-only and an archived directory cannot be a process working directory. Supply real filesystem paths for tools that require them.

## How to apply it

1. Inventory assets, native binaries, helper programs, templates and mutable output. Map each item to the actual release path. Distinguish files read by Electron from paths passed to external tools unaware of the archive format.
2. When a helper requires an ordinary path, include that resource in the approved unpacked set. Resolve it from the installed resources location. Keep writable output in a separate app-owned directory. Avoid unpacking the entire application as a workaround.

## Worked example

A packaged converter receives an archived template folder as its working directory. The renderer can display the template but the converter cannot enter the folder. Stage the required template in a real directory and retry.

## Acceptance check

Launch from an unrelated current directory and a path containing spaces. The helper finds its inputs and writes no files into the installation tree.

## Reference

[Electron • ASAR archives](https://www.electronjs.org/docs/latest/tutorial/asar-archives)

Original theFactory guidance prepared 2026-12-21. Match the reference to the installed target before relying on it. See the [pack guide](README.md).
