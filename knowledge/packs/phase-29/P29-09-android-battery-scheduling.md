# P29-09 · Constrain background work to protect battery life

**Suggested agent IDs** 58, 49

**Deliverable** Matched scheduling experiment with deadlines, queue completion and energy readings

## Quick guidance

Evaluate Android background scheduling by comparing urgent sync completion and deferred work against battery measurements under matched constraints. Count pending jobs so unfinished work cannot masquerade as savings.

## Acceptance criteria library

A performance tester seeds identical devices or repeated runs on one device with the same queue, network conditions, screen state and starting charge. Specify deadlines by job class. Allow a user-requested submission on an available permitted connection. Batch deferrable catalog downloads behind unmetered connectivity and suitable battery state. Record scheduler decisions and completed bytes.

## Worked example

Compare immediate scheduling with batching for one submission and twelve catalog updates. Start on metered connectivity, introduce Wi-Fi after ten minutes and observe through a fixed thirty-minute window. The submission must meet the agreed one-minute test deadline when connected. Catalog work may wait until constraints clear.

## Acceptance check

Capture elapsed times, pending work, retries and energy readings using the same measurement method across repeated trials. Reject a battery improvement claim if the candidate transfers less required data, misses the urgent deadline or leaves eligible work unfinished at cutoff.

## Reference

[Android battery scheduling](https://developer.android.com/develop/background-work/background-tasks/optimize-battery)
