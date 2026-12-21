# P22-17 · Recalculate permissions after a record owner changes

**Suggested agent IDs** 05, 44, 10

**Deliverable** Before-and-after case access matrix

## Quick guidance

Before transferring a Dataverse case, list every path that grants access. Evaluate read and write separately for the former owner, the new owner and a control user. Record the business reason for each surviving grant.

## Decision matrix

In a test environment transfer case C17 from Jo to Lee. Both have basic case privileges. For each row, isolate the named additional grant. Inspect the actual assignment and sharing configuration first.

| Access path for Jo | Expected after transfer | Discriminating check |
|---|---|---|
| Owner only, no retained share | No access | Confirm records were reassigned and check for implicit sharing |
| Independent team read access | Read only | Compare another member with a user outside the team |
| Business unit write privilege covering the case | Write remains possible | Compare a case outside the covered unit |
| Existing direct read share | Read while the share remains valid | Inspect the grant and its owner |

A change to the owner label cannot demonstrate revocation. If policy forbids retained access, resolve the specific grant before closing the transfer.

## Acceptance check

Capture effective permissions and actual read and edit outcomes before and after reassignment. Verify Lee can perform assigned work and the unrelated control user remains excluded. Explain each difference with a grant or block approval.

## Reference

[Dataverse • Ownership-based security](https://learn.microsoft.com/en-us/power-platform/admin/wp-security-cds)
