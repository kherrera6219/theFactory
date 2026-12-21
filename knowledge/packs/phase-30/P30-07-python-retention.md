# P30-07 · Locate retained Python allocations between requests

**Suggested agent IDs** 14, 49, 55

**Deliverable** Allocation traceback and retention comparison

## Quick guidance

Compare Python tracemalloc snapshots around equal work to locate allocations still present after requests complete. Separate retained traced objects from resident process memory and untraced native allocations.

## Troubleshooting tree

Start tracing before the relevant allocations. Capture a warmed baseline and follow-up snapshots after each completed batch, using equivalent cleanup points. If one traceback’s retained bytes and block count rise consistently, ask its owner to inspect references. If traced memory stabilizes while process memory grows, investigate allocator behavior and native libraries separately.

## Worked example

On a pinned Python release in a Linux container with two virtual CPUs and 4 GiB RAM, process five batches of 2,000 identical synthetic records. Compare snapshot differences by traceback. A report cache retains every result even though the input keys repeat.

## Acceptance check

Record bytes, block counts, resident memory and correct outputs per batch. Repeat after bounding the cache. Stop if tracing consumes the safety margin. A smaller final snapshot alone cannot establish that total process growth is resolved.

## Reference

[Python • tracemalloc](https://docs.python.org/3/library/tracemalloc.html)
