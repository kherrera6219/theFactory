# P32-06 · Separate minimum usable scope from negotiable commitments

**Suggested agent IDs** 01, 02, 10

**Deliverable** Timeboxed scope table with tested workarounds and a capacity cut line.

## Quick guidance

Protect the smallest usable release by testing each proposed requirement against a credible workaround and reduced capacity.

## Decision matrix

Define the user outcome and release window first. For a two-week intake pilot, operators must receive each request and issue a traceable receipt. The PM asks what users could do if each proposed feature were missing.

| Capability | Days | Workaround | Priority |
| --- | ---: | --- | --- |
| Store request | 3 | No durable alternative | Must |
| Assign receipt ID | 2 | Manual IDs collide | Must |
| Email receipt | 2 | Copy displayed ID | Should |
| Saved filters | 1 | Search manually | Could |

## Worked example

Eight available days cover all four items. With six days, drop saved filters first and defer email because its two-day implementation cannot fit the remaining day. Bulk import stays outside this window.

## Acceptance check

Run intake with email disabled. Verify the operator can retrieve a request from its displayed ID. If capacity falls below five days, reopen the pilot decision with the sponsor.

## Reference

[Agile Business Consortium • MoSCoW prioritisation](https://www.agilebusiness.org/dsdm-project-framework/moscow-prioritisation.html)
