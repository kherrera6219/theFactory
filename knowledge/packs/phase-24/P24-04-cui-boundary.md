# P24-04 · Define the nonfederal CUI processing boundary

**Suggested agent IDs** 08, 05, 56

**Deliverable** CUI flow and component inventory

## Quick guidance

When the agreement adopts SP 800-171 Revision 3, trace controlled unclassified information through processing, storage, transmission and the components that protect those functions. Classify from actual flows and contractual scope.

## Reference architecture
A supplier converts a fictional file on an isolated workstation. The media custodian owns intake and release. The application owner controls parsing and temporary files. The storage team owns backups. An identity administrator manages access.

    Approved media -> isolated converter -> controlled output


## Acceptance check


                       temporary store -> backup

The identity service protects the converter even when it never receives file contents. A shared diagnostic collector may receive error excerpts. Mark that path unresolved until reviewed. A diagram that stops at the workstation enclosure misses both dependencies.

## Reference

[NIST SP 800-171 Rev. 3](https://csrc.nist.gov/pubs/sp/800/171/r3/final)
