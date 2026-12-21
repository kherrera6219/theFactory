# P19-19 · Fence a former leader after lease expiry

Check that the write target can reject obsolete authority after a new coordinator takes over. A paused process can outlive its lease.

## Acceptance criteria library

The reliability tester starts two schedulers against a disposable coordinator and a write target that atomically enforces increasing leadership epochs.

1. A acquires epoch 10. Pause A before its scheduled write.
2. After expiry, B acquires epoch 11 and registers it at the target. B commits the scheduled result.
3. Resume A with epoch 10. The target must reject the stale epoch even if A still believes it is leader.

If the target cannot enforce authority, move writes behind a component that can or keep the operation disabled during ambiguity.

## Acceptance check

Capture coordinator transitions and target acknowledgments. Require one committed result, one stale rejection and no duplicate effect. A log claiming that B won is insufficient evidence.

**Deliverable** — Leadership transition trace

## Reference

[Microsoft · Leader Election Pattern](https://learn.microsoft.com/en-us/azure/architecture/patterns/leader-election)
