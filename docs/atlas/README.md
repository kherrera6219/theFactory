# Architecture atlas

Document version: 1.0.0
Last updated: 2026-12-21
Status: Reference
Audience: Evaluators, operators and developers

**[Open the offline explorer](index.html)** · [Master index](../MASTER_INDEX.md) · [Glossary](../GLOSSARY.md)

Open index.html in a browser. Search by subject, agent ID or playbook. Select a diagram node to inspect it. The explorer works as a single file. Keep the directory structure for relative links to repository documents and code. The ZIP includes offline guidance. Repository links require the source checkout.

Source review means a reading of this version of the code. Guides show recommended sequences or examples. Proposals do not claim an implemented deployment. Reference maps organize lookup material. No live status is inferred.

## Architecture

| ID | View | Scope |
|---|---|---|
| TF-D01 | [System architecture](D01.md) | Source review |
| TF-D02 | [Component relationships](D02.md) | Source review |
| TF-D03 | [Agent organization](D03.md) | Source review |
| TF-D04 | [Activation and delegation](D04.md) | Source review |
| TF-D05 | [Mission lifecycle](D05.md) | Source review |
| TF-D06 | [Parallel slice execution](D06.md) | Guide |
| TF-D07 | [Six protocol lanes](D07.md) | Source review |
| TF-D08 | [Six data services](D08.md) | Source review |

## Security & data

| ID | View | Scope |
|---|---|---|
| TF-D09 | [Customer source flow](D09.md) | Source review |
| TF-D10 | [Provider communication](D10.md) | Source review |
| TF-D11 | [Credential lifecycle](D11.md) | Source review |
| TF-D12 | [Trust boundaries](D12.md) | Source review |
| TF-D13 | [Authentication and access](D13.md) | Source review |
| TF-D14 | [TLS and certificates](D14.md) | Source review |
| TF-D15 | [Audit evidence chain](D15.md) | Source review |
| TF-D16 | [Sandbox isolation](D16.md) | Source review |

## Intelligence

| ID | View | Scope |
|---|---|---|
| TF-D17 | [Knowledge Lake structure](D17.md) | Source review |
| TF-D18 | [Pack publication](D18.md) | Source review |
| TF-D19 | [Retrieval and fallback](D19.md) | Source review |
| TF-D20 | [Model selection](D20.md) | Source review |
| TF-D21 | [Spend controls](D21.md) | Source review |
| TF-D22 | [Prompt caching](D22.md) | Source review |
| TF-D23 | [LogicNode decisions](D23.md) | Source review |
| TF-D24 | [QC and repair](D24.md) | Source review |

## Software delivery

| ID | View | Scope |
|---|---|---|
| TF-D25 | [New software creation](D25.md) | Source review |
| TF-D26 | [ZIP repository intake](D26.md) | Source review |
| TF-D27 | [Legacy modernization](D27.md) | Guide |
| TF-D28 | [Cross-platform porting](D28.md) | Guide |
| TF-D29 | [Behavioral equivalence](D29.md) | Guide |
| TF-D30 | [Build and delivery](D30.md) | Source review |
| TF-D31 | [Git workspace](D31.md) | Source review |
| TF-D32 | [Dependencies and SBOM](D32.md) | Guide |

## Operations

| ID | View | Scope |
|---|---|---|
| TF-D33 | [Windows desktop](D33.md) | Source review |
| TF-D34 | [Startup sequence](D34.md) | Source review |
| TF-D35 | [Container network](D35.md) | Source review |
| TF-D36 | [Private deployment](D36.md) | Proposed |
| TF-D37 | [Air-gapped deployment](D37.md) | Proposed |
| TF-D38 | [Backup and recovery](D38.md) | Guide |
| TF-D39 | [Failure diagnosis](D39.md) | Guide |
| TF-D40 | [Upgrade and rollback](D40.md) | Guide |

## Mind maps

| ID | View | Scope |
|---|---|---|
| TF-M01 | [Product capabilities](M01.md) | Reference |
| TF-M02 | [Agent intelligence](M02.md) | Reference |
| TF-M03 | [Knowledge Lake](M03.md) | Reference |
| TF-M04 | [Security controls](M04.md) | Reference |
| TF-M05 | [Modernization](M05.md) | Reference |
| TF-M06 | [Enterprise architecture](M06.md) | Reference |

## Maintaining the atlas

Edit the Mermaid sources in source/. The first comment holds metadata, each node has a following description comment, and edges use numeric node IDs. Preserve node count and order for the layout. For the four data-driven views D03, D05, M02 and M03, edit the underlying roster, lifecycle or pack catalog. Their source files are regenerated. Edit M01, M04, M05 and M06 branch comments to change linked diagram IDs.

Run `python scripts/architecture_atlas.py` to rebuild and `python scripts/architecture_atlas.py --check` to compare. Record the revision in the source metadata, then update the [document register](../DOCUMENTATION_STANDARDS.md). A TF-D or TF-M number identifies a view. Its accompanying guide also has a permanent publication number in the master index.
