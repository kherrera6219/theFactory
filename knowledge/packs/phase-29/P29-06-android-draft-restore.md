# P29-06 · Restore Android state after process recreation

**Suggested agent IDs** 58, 29

**Deliverable** Android process and activity recreation matrix with draft revision readbacks

## Quick guidance

Separate Android UI restoration from durable edit recovery. Compare activity rotation, system process loss and a fresh launch using the same saved draft and navigation context.

## Acceptance criteria library

A mobile tester opens a draft backed by local storage. Persist edits before acknowledging a successful save. Use saved state for small reconstruction hints such as draft ID, selected tab and scroll position. Reload actual content from the repository. A ViewModel can retain state across rotation but cannot guarantee recovery after the process disappears.

## Worked example

Edit inspection 32, save quantity seven and select the Notes tab. Rotate the device, then background the app long enough to save state. Simulate system process loss while retaining its task. Reopen through Recents and verify a new process restores inspection 32, Notes and quantity seven.

## Acceptance check

Run a separate fresh-launch test without saved navigation state. Require the draft to remain accessible even when the tab resets. Record process IDs, draft revision, restored screen and storage writes. Reject duplicate saves or a restored hint overriding newer durable data.

## Reference

[Android saving UI states](https://developer.android.com/topic/libraries/architecture/saving-states)
