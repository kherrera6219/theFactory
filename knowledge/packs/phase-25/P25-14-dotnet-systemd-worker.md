# P25-14 · Replace a Windows service host with Linux systemd

**Suggested agent IDs** 48, 27, 55

**Deliverable** Linux service lifecycle diagram and readiness, shutdown and restart evidence

## Quick guidance

Host a former Windows .NET service under Linux systemd. Separate worker logic from host notifications, bind readiness to initialization and verify cancellation with the deployment account.

## Reference architecture

Keep the queue consumer and its checkpoint repository independent of platform lifecycle APIs. Configure the Linux host with UseSystemd and a Type=notify unit. Give the service account access to the queue and its own state directory. Complete essential initialization in the startup path before reporting readiness. A detached shell launcher would obscure the process whose lifetime the manager must supervise.

## Worked example

A label worker validates its configuration, opens the checkpoint and starts consuming order IDs. When stopped during order 42, it stops accepting inputs, observes cancellation and checkpoints only completed work. On restart, a stable order ID protects against repeated dispatch if the last acknowledgment was lost.

## Acceptance check

Run the installed unit with the intended account. Capture readiness, stop duration and recovered order IDs. Deny checkpoint access in a test environment and verify startup fails visibly without consuming orders or triggering an uncontrolled restart cycle.

## Reference

[Microsoft • UseSystemd](https://learn.microsoft.com/en-us/dotnet/api/microsoft.extensions.hosting.systemdhostbuilderextensions.usesystemd)
