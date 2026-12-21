# Phase 22 · Enterprise application development

These 20 review drafts use synthetic data and local example policies. Validate the product edition, permissions, financial rules and workflow configuration before applying them. [Sources](../../../docs/knowledge/v3-sources/phase-22.csv) · [Manifest](manifest.json) · [Questions](acceptance.json)

## Inventory approval walkthrough

1. Start with the [read-only inventory export](../phase-19/P19-01-modular.md). Keep B17 unchanged. In a separate test ledger use P22-01 to reconcile 12 recorded units with 10 counted.
2. Run P22-11 as an independent valuation variant. Supersede the prior approval after a price change. Try the earlier receipt and check the balance remains 12. Then post the approved revision twice and verify a single reduction to 10.
3. Repeat with an identically numbered item in Birch. Retain before-and-after balances for both tenants, the source snapshot, decision history and posting ID. Only Cedar may change. Apply P22-18 to test the published report under separate viewer identities.

## Decisions

- [P22-01 · Route an inventory count discrepancy for approval](P22-01-count-adjustment.md)
- [P22-02 · Prevent double allocation of reserved stock](P22-02-reservation-race.md)
- [P22-03 · Account for goods in transit between warehouses](P22-03-warehouse-transit.md)
- [P22-04 · Exclude expired lots during order allocation](P22-04-batch-eligibility.md)
- [P22-05 · Trace serialized assets through returns](P22-05-serial-return.md)
- [P22-06 · Gate received goods on inspection results](P22-06-lot-inspection.md)
- [P22-07 · Separate accepted and rejected purchase quantities](P22-07-receipt-buckets.md)
- [P22-08 · Reverse a financial posting without erasing history](P22-08-journal-reversal.md)
- [P22-09 · Enforce an accounting period close by document class](P22-09-period-lock.md)
- [P22-10 · Allocate partial payments across outstanding invoices](P22-10-payment-allocation.md)
- [P22-11 · Invalidate stale approval after an adjustment changes](P22-11-approval-revision.md)
- [P22-12 · Handle approval outcomes beyond yes and no](P22-12-approval-responses.md)
- [P22-13 · Review CRM duplicates without merging unrelated contacts](P22-13-crm-duplicates.md)
- [P22-14 · Prevent external CRM sync from creating duplicate records](P22-14-crm-upsert.md)
- [P22-15 · Keep lead qualification linked to existing accounts](P22-15-lead-links.md)
- [P22-16 · Distinguish tenant suspension from permanent offboarding](P22-16-tenant-lifecycle.md)
- [P22-17 · Recalculate permissions after a record owner changes](P22-17-record-ownership.md)
- [P22-18 · Test tenant isolation on published analytics](P22-18-analytics-isolation.md)
- [P22-19 · Choose reporting grain before aggregating order metrics](P22-19-reporting-grain.md)
- [P22-20 · Expose stale history after an incremental analytics refresh](P22-20-historical-refresh.md)
