# P27-08 · Design truthful empty and unavailable panel states

**Suggested agent IDs** 42, 01, 10

**Deliverable** Shipment panel state inventory

## Quick guidance

Separate first use, zero matches, denied access and request failure with distinct dashboard panel messages and recovery actions.

## Engineering template

The product designer records the panel, observed response, permission state, active filters, visible message, permitted action and information to suppress. Review when permission rules change or an endpoint adds an outcome. Require an explicit successful result before claiming there are no records.

## Worked example

Synthetic Shipments panel

| Condition | Message | Action |
|---|---|---|
| Authorized new account, creation allowed | Create your first shipment | Create shipment |
| Successful query with no matches | No shipments match these filters | Clear filters |
| Access denied | Shipment access required | Request access |
| Timed out | Shipments could not load | Retry |

Clear any old list and count immediately on access denial. Preserve the selected filters across a retry so a transient outage leaves the user's question intact.

## Acceptance check

Replay each response after a populated view. Save screenshots, accessible text and the next action taken. Fail if denied views expose prior totals or if an outage invites duplicate creation.

## Reference

[IBM Carbon Design System empty states](https://carbondesignsystem.com/patterns/empty-states-pattern/)
