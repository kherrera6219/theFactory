# P30-10 · Set an I/O budget for storage-sensitive workloads

**Suggested agent IDs** 09, 49, 55

**Deliverable** Storage workload record and verification results

## Quick guidance

Record a safe fio workload on disposable files, confirm achieved queue depth and validate data integrity before accepting a storage budget.

## Engineering template

The storage engineer records the target path and isolation evidence, capacity limit, filesystem, engine, block size, access pattern, read ratio, concurrency, depth, cache policy, duration, verification method and service objectives. Review the budget after storage class or driver changes. Exclude production volumes and raw devices.

## Worked example

Create a dedicated 4 GiB test file on an isolated Linux VM with four virtual CPUs, 8 GiB RAM and a disposable NVMe volume. Prefill the file. Run three 120-second fio trials using io_uring, one job, depth 16, direct I/O and random 8 KiB operations with 70% reads. Run a separate write and verify pass using fio checksums.

## Acceptance check

Retain depth distributions, operations per second, MiB per second and separate read and write p99 latencies. Require zero verification errors and p99 reads below the example 5 ms limit. Investigate shallow achieved depth before claiming depth-16 performance.

## Reference

[fio • Flexible I/O tester](https://fio.readthedocs.io/en/latest/fio_doc.html)
