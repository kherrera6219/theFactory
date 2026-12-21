# P29-08 · Verify Android assistive navigation on device

**Suggested agent IDs** 58, 52

**Deliverable** TalkBack and Switch Access journey record with automated findings and completion evidence

## Quick guidance

Verify a complete Android workflow using TalkBack and Switch Access on a device. Pair automated findings with focus order, spoken state, error recovery and successful task completion.

## Acceptance criteria library

An accessibility tester prepares a saved address form with one required field empty. Run automated label and touch checks first. Then complete the same journey separately with TalkBack gestures and switch scanning, without fallback taps. Record device, OS, accessibility settings, scan mode and app version so another tester can reproduce any failure.

## Worked example

Open Edit address, navigate to Save and submit the incomplete form. Confirm that the missing postal code is discoverable and its message is associated with the correct field. Correct it, save again and dismiss the confirmation. Focus should return to the updated address with an understandable result.

## Acceptance check

Record spoken labels, scan sequence, unreachable controls, error announcements and the persisted address. Fail either path for trapped focus, indistinguishable actions or a required gesture with no accessible alternative. Keep manual failures open even if automated checks pass.

## Reference

[Android accessibility testing](https://developer.android.com/guide/topics/ui/accessibility/testing)
