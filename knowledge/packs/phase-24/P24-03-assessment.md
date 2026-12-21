# P24-03 · Choose an assessment method for a shared control

**Suggested agent IDs** 08, 60, 10

**Deliverable** Assessment objective and evidence log

## Quick guidance

Start with an assigned SP 800-53A objective. Identify the objects that can show implementation, who can provide them and the required depth and coverage. Keep unassessed parts distinct from adverse results.

## Acceptance criteria library
The assessor considers account removal across a customer application and a managed identity service. In a disposable tenant, create two fictional accounts and assign one to a managed group.

| Method | Action | Expected observation |
|---|---|---|
| Examine | Compare the removal ticket with the application record | Same identifier and effective time |
| Interview | Ask the service owner who handles late group updates | Named escalation owner and process |
| Test | Disable one fixture account and repeat access | Access denied for that account while the control remains usable |

The provider's internal processing is outside this sample. Request its evidence separately.

## Acceptance check

Preserve the observation, interview question, result and sample limits for each objective. A missing provider response stays unassessed. A successful application test alone cannot close it.

## Reference

[NIST SP 800-53A Rev. 5 Release 5.2.0](https://csrc.nist.gov/pubs/sp/800/53/a/r5/final)
