# P22-06 · Gate received goods on inspection results

**Suggested agent IDs** 01, 10, 60

**Deliverable** Lot inspection decision table

## Quick guidance

For incoming quality inspection, bind the item, supplier, lot and receipt to an approved inspection template. Specify numeric limits, units, categorical observations and required readings. Keep a missing result distinct from a failed measurement. Require evidence before releasing stock.

## Acceptance criteria library

The fixture requires both width within 19.5–20.5 mm inclusive and an intact seal. Record the template revision and lot ID on every decision.

| Actor | Setup | Action | Expected result and evidence |
|---|---|---|---|
| Inspector | Lot A, intact seal | Record 20.5 mm | Pass both checks and retain boundary reading |
| Inspector | Lot B, damaged seal | Record 20.0 mm | Fail seal check and record reason |
| Receiver | Lot C, no inspection | Request release | Hold pending inspection and record missing reference |

## Worked example

Lots A and B share an item number. Linking A’s successful inspection to B must fail the lot check. If local policy permits a manual disposition, preserve the original observations and record the reviewer and reason separately.

## Acceptance check

Also test 20.6 mm with an intact seal. Confirm no failed or uninspected lot enters available stock through automatic release.

## Reference

[ERPNext • Quality Inspection](https://docs.frappe.io/erpnext/user/manual/en/quality-inspection)
