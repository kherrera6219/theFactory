# theFactory — Architectural Diagrams Directory

Document version: 2026.12.21
Last updated: 2026-12-21
Status: Reference
Audience: Developers and operators

Use the [architecture atlas](../atlas/README.md) as the current visual reference. Open the [interactive explorer](../atlas/index.html) locally. These earlier views are retained for cross-references. For current role coverage, protocol lanes, transport settings and deployment assumptions consult the [role directory](../atlas/D03.md), [protocol guide](../atlas/D07.md), [TLS overview](../atlas/D14.md) and [network topology](../atlas/D35.md).

## Standalone Diagram Catalog

This directory contains standalone `.mermaid` source files for each viewpoint, allowing modular integration, editing, and version tracking:

1. **[01_system_context.mermaid](01_system_context.mermaid)**: C4 Level 1 diagram illustrating the system boundary, external actors, and public integrations.
2. **[02_container_architecture.mermaid](02_container_architecture.mermaid)**: C4 Level 2 diagram detailing selected services and historical storage topology.
3. **[03_component_orchestrator.mermaid](03_component_orchestrator.mermaid)**: C4 Level 3 diagram showcasing the modules, engines, and storage facade of the Orchestrator.
4. **[04_component_api_gateway.mermaid](04_component_api_gateway.mermaid)**: C4 Level 3 diagram detailing OAuth, OIDC, rate limiting, and SSE controllers in the API Gateway.
5. **[05_component_protocol_bus.mermaid](05_component_protocol_bus.mermaid)**: C4 Level 3 diagram detailing 6-protocol routing, validator schemas, and backpressure in the Protocol Bus.
6. **[06_mission_intake_lifecycle_sequence.mermaid](06_mission_intake_lifecycle_sequence.mermaid)**: Dynamically mapping end-to-end mission launch, review verification, and completion sequence.
7. **[07_agent_hierarchy_delegation.mermaid](07_agent_hierarchy_delegation.mermaid)**: The cognitive topology of the 41-agent hierarchical tiers.
8. **[08_data_information_flow.mermaid](08_data_information_flow.mermaid)**: Storage plane synchronization including relational checkpoints, vector knowledge indexes, graph concept mappings, and S3-offloaded storage.
9. **[09_security_trust_boundaries.mermaid](09_security_trust_boundaries.mermaid)**: Highlighting Mutual TLS links, auth zones, Windows DPAPI keystore, and LLM safety filters.
10. **[10_deployment_infrastructure.mermaid](10_deployment_infrastructure.mermaid)**: Standard docker-compose layout, service profiles (condensed vs. full-dedicated), and environment overlays.

---

## Maintenance

Use a local Mermaid editor for source files. The [atlas guide](../atlas/README.md) explains offline rendering and validation. Keep proprietary architecture data inside the approved environment.
