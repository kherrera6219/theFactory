# P24-16 · Match payment channels to the adopted PCI DSS edition

**Suggested agent IDs** 08, 44, 59

**Deliverable** Payment flow and standard edition register

## Quick guidance

Identify each payment channel and its operating parties before assessing scope. The PCI SSC library lists PCI DSS v4.0.1. Confirm the edition and applicable dates accepted for the engagement before assigning evidence.

## Reference architecture
A merchant redirects browser checkout to a provider. Its support desk also receives telephone orders through a separate terminal. Draw the paths separately.

    Shopper -> merchant checkout -> hosted payment page
                                  -> status return to merchant
    Support operator -> payment terminal -> payment provider

The merchant owns the redirect and status handler. Obtain the provider's service boundary and trace any logs, administrative connections and status messages. The support lead documents terminal access. Excluding the telephone channel because the website uses a hosted page would leave an entire flow unreviewed.

## Acceptance check

Run a provider-approved synthetic transaction per channel. Compare observed destinations and returned fields with the drawing. Record unresolved connections for the assessor. Retain redacted evidence, the selected edition and who accepted scope.

## Reference

[PCI SSC Document Library PCI DSS v4.0.1](https://www.pcisecuritystandards.org/document_library/)
