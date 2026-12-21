# P24-09 · Classify CMMC assessment assets and service providers

**Suggested agent IDs** 08, 48, 54

**Deliverable** Assessment scope and provider map

## Quick guidance

Use the assigned assessment level and the asset categories in 32 CFR 170.19. Document what each asset does, what data it handles and whether it protects other components. Include external service relationships.

## Reference architecture
For a synthetic Level 2 review, the workstation processes controlled files. An internal management system provides protection functions. A vendor operates a monitoring service whose telemetry fields remain uncertain.

    Managed workstation -> controlled file store
              ^
       management team -> external monitoring service

The system owner records the workstation and file store as candidate CUI assets. The management owner documents security protection functions. The provider owner supplies the service description, data types and responsibility split. An unrelated training device needs separation evidence before exclusion. Physical disconnection alone cannot classify a shared service.

## Acceptance check

Reconcile the diagram with the asset list and system security plan. Have the assessor challenge the training device exclusion. Leave unknown provider data handling unresolved and identify the reviewer who can settle it.

## Reference

[32 CFR § 170.19 CMMC scoping](https://www.ecfr.gov/current/title-32/subtitle-A/chapter-I/subchapter-G/part-170/section-170.19)
