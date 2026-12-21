# P27-09 · Prevent live progress announcements from overwhelming users

**Suggested agent IDs** 52, 42, 10

**Deliverable** Live progress transcript and triage tree

## Quick guidance

Diagnose excessive screen reader progress announcements and missing final outcomes without moving keyboard focus.

## Troubleshooting tree

If a reader repeats each percentage, compare the event stream with changes to the live region. Route duplicate announcements from multiple widgets to the interface owner. For one noisy region, ask the progress component owner to group events into meaningful stages.

If the final result is silent, check whether the status region exists before updating its text and remains mounted afterward. Escalate persistent silence with browser and assistive technology versions. Reserve urgent interruptions for failures requiring immediate attention.

## Worked example

A reviewer filters the job list during a 100-event import. Keep visual percentages current. Announce "Import started" and "Import complete, 98 accepted, 2 rejected" through a polite status region. A separate failed run reports the required action and provides a visible Retry control.

## Acceptance check

Replay both runs and save the announcement transcript alongside focus changes. Stop when the reviewer hears the outcome once, retains filter focus and can reach Retry independently on failure.

## Reference

[W3C WCAG 2.2 Understanding Status Messages](https://www.w3.org/WAI/WCAG22/Understanding/status-messages.html)
