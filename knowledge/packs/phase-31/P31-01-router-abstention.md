# P31-01 · Choose when the router must abstain

**Suggested agent IDs** 03, 02, 60

**Deliverable** Routing abstention policy comparison

## Quick guidance

Route mixed-language requests using evidence about the requested change. Escalate conflicting targets and measure wrong assignments separately from clarification delays.

## Decision matrix

| Policy | Advantage | Cost |
|---|---|---|
| Route by dominant language | Immediate assignment | Generated files can dominate |
| Ask every time | Captures intent | Blocks clear requests |
| Route with evidence | Saves routine questions | Needs a conflict rule |

Prefer the third policy when an approved target and the affected build agree. Ask one focused question when they conflict. Never infer a replacement language from source volume alone.

## Worked example

A ZIP contains mostly generated JavaScript. The operator requests a Python importer fix. Route to Python when the affected module confirms that request. If the brief also demands a Go rewrite, clarify which deliverable takes priority.

## Acceptance check

Label clear and ambiguous fixtures independently. Replay each policy on identical inputs. Report wrong assignments, justified abstentions, answered clarifications, critical-path elapsed time and total spend divided by accepted results. If none pass, leave unit cost undefined.

## Reference

[Anthropic • Building effective agents](https://www.anthropic.com/engineering/building-effective-agents)
