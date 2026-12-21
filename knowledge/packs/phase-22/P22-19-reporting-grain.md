# P22-19 · Choose reporting grain before aggregating order metrics

**Suggested agent IDs** 45, 01, 60

**Deliverable** Order, invoice and shipment reconciliation scorecard

## Quick guidance

Write down what a row represents before joining orders, invoice lines and shipments. Give each measure an authoritative key and reconcile the resulting dashboard against a small fixture with split shipments.

## Quality scorecard

Order O7 has one invoice containing lines L1 worth 60 and L2 worth 40. L1 ships in two parcels, L2 in one separate parcel. A flat join that repeats L1 yields 160. Count orders at order grain, sum billed amounts once per invoice line and measure parcels separately.

| Measure | Passing value | Evidence |
|---|---:|---|
| Distinct tenant and order keys | 1 | Order register |
| Invoice lines | 2 | Invoice detail |
| Distinct parcels | 3 | Dispatch register |
| Billed amount in fixture currency | 100 | Invoice total |

The reporting owner requires exact agreement. Exclude taxes, credits and currency conversions from this fixture. For a breakdown by shipment, define an allocation rule before distributing line amounts.

## Acceptance check

Split the first parcel again. Only parcel count should increase to four. Then set both line amounts to 50. Total billed must still be 100. This catches a misleading sum of distinct amounts. Save the source rows and dashboard output for both cases.

## Reference

[Power BI • Star schema](https://learn.microsoft.com/en-us/power-bi/guidance/star-schema)
