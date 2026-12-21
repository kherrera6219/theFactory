# Phase 9 · Legacy repository discovery

V2 pack for read-only intake before a modernization estimate. These 14 playbooks identify what a supplied export contains, what it omits and how confidently the team can identify its build targets. The [manifest](manifest.json) lists candidate documents. This guide and the [query fixtures](acceptance.json) are supporting material.

## Intake rehearsal

Use a synthetic ZIP listing with a dashboard, a nightly COBOL job, a missing copybook, an empty submodule folder and an image stored as a Git LFS pointer. Use no live data, network access or project execution.

1. Record the supplied archive identity and normalized member inventory. A second fixture with two conflicting destination names must block staging.
2. Record the dashboard and batch job as separate targets. Mark the COBOL source form according to the supplied lines. Leave the compiler dialect unconfirmed if the build listing is absent.
3. List the missing copybook, submodule revision evidence and image bytes separately. Assign an owner and affected target to each prerequisite. Never fill gaps with downloads during discovery.
4. Return a decision per target. Static inspection can continue while a missing dependency prevents an executable baseline. Do not claim successful conversion or estimate production parity from file counts.

For each finding record a source locator, observed evidence, confidence, owner, affected target and next decision. Confirmed facts require direct evidence. An inference stays provisional until corroborated. Unknowns remain explicit. Store private details only in the authorized project.

## Playbooks

| ID | Topic | Agent IDs |
|---|---|---|
| [P9-01](P9-01-zip-inventory.md) | Inventory ZIP members before unpacking | 46, 39, 05 |
| [P9-02](P9-02-snapshot.md) | Distinguish a source archive from a release | 07, 46, 61 |
| [P9-03](P9-03-gitlinks.md) | Resolve missing Git submodule evidence | 07, 39, 46 |
| [P9-04](P9-04-lfs.md) | Identify missing Git LFS assets | 39, 42, 43, 46 |
| [P9-05](P9-05-language-evidence.md) | Classify mixed-language repositories by build target | 61, 62, 46 |
| [P9-06](P9-06-cobol-dialect.md) | Identify COBOL source form and compiler assumptions | 63, 61, 46 |
| [P9-07](P9-07-fortran-flags.md) | Recover Fortran form and build flags | 64, 61, 46 |
| [P9-08](P9-08-git-attributes.md) | Preserve checkout transformations and encoding evidence | 07, 47, 46 |
| [P9-09](P9-09-protobuf-inputs.md) | Locate the source of generated Protobuf clients | 44, 59, 39 |
| [P9-10](P9-10-maven-structure.md) | Separate Maven parents from reactor modules | 26, 39, 46 |
| [P9-11](P9-11-msbuild-imports.md) | Recover inherited MSBuild configuration | 27, 48, 46 |
| [P9-12](P9-12-cmake-presets.md) | Identify the complete CMake toolchain profile | 20, 21, 09, 48 |
| [P9-13](P9-13-python-entrypoints.md) | Map Python console commands and plugin entry points | 14, 39, 59 |
| [P9-14](P9-14-satellite-resources.md) | Audit missing localized resources in .NET deliveries | 27, 53, 48 |

## Offline preview

```powershell
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-09 --check-acceptance knowledge/packs/phase-09/acceptance.json
```

These fixtures check lexical ranking. They do not verify actual repository parsing or authorize database publication.
