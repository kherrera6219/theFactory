# P25-09 · Rebuild VB6 validation order in Windows Forms

**Suggested agent IDs** 65, 27, 42

**Deliverable** Keyboard and pointer event trace with validation and persistence counts

## Quick guidance

Test VB6 to Windows Forms validation order across keyboard, mouse and cancellation paths. Preserve edits, prevent invalid writes and detect duplicate event subscriptions.

## Acceptance criteria library

A form tester records the original focus transitions, validation callbacks and storage calls for each exit path. Configure the replacement's CausesValidation and AutoValidate behavior deliberately. Keep persistence in one save command and make it check the full form. Use field validation to expose errors without committing data. Mouse and keyboard focus changes may produce different callback orders.

## Worked example

Enter an invalid quantity of minus one. Try Tab, click Save and invoke the keyboard shortcut from separate fresh runs. Each should preserve the attempted value and display a correction message with no database writes. Correct the value to four and save once. A separate Cancel path follows the legacy discard confirmation.

## Acceptance check

Reopen the form twice to reveal duplicate handlers. Capture event names, focused field, validation results, confirmation response and write count. Accept equivalent user outcomes across input paths even when framework event names differ.

## Reference

[Microsoft • Windows Forms event order](https://learn.microsoft.com/en-us/dotnet/desktop/winforms/order-of-events-in-windows-forms)
