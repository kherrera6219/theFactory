# Phase 7 · Additional specialist languages

These 13 draft playbooks complete the planned language coverage alongside the [build reliability](../phase-02/README.md) and [migration](../phase-04/README.md) packs. Each entry pairs a language-specific failure mode with an observable check.

## Evidence for a specialist review

1. Identify the actual compiler or interpreter, language edition, target platform, dependency resolution and test command. A link to current documentation cannot establish support in an older environment.
2. Record the representative input, boundary case and expected value, shape, error or diagnostic. Describe intentional differences before comparison. Keep invalid compile fixtures separate from shipped source.
3. Run authorized code checks through the existing sandbox. Record revision, tool version, actual output and result. A missing dependency or incompatible runtime leaves the relevant check unverified.
4. For a port, compare the same fixture with the approved source behavior. Check units and types before values. Give a deterministic reproduction to the independent reviewer.

## Example review

Compare a dataset with four balances and two rates in R and MATLAB. If rates belong to accounts, require a key match before arithmetic. A silently recycled vector and an expanded matrix can both contain plausible numbers. Require one output per account and an explicit policy for missing rates.

## Playbook index

| ID | Decision | Suggested agents |
|---|---|---|
| [P7-01](P7-01-c-conversions.md) | Validate C integer conversions and object lifetime | 20, 19 |
| [P7-02](P7-02-cpp-raii.md) | Make C++ resource ownership visible in interfaces | 21, 19 |
| [P7-03](P7-03-rust-result.md) | Design Rust ownership and recoverable errors | 22 |
| [P7-04](P7-04-ruby-encoding.md) | Keep Ruby text decoding and I/O failures explicit | 16 |
| [P7-05](P7-05-kotlin-coroutines.md) | Control Kotlin nullability and coroutine lifetimes | 29 |
| [P7-06](P7-06-scala-types.md) | Model Scala 3 outcomes with explicit cases | 28 |
| [P7-07](P7-07-zig-allocators.md) | Match Zig allocation and cleanup to the pinned release | 23 |
| [P7-08](P7-08-r-recycling.md) | Detect silent vector recycling and missingness in R | 33 |
| [P7-09](P7-09-matlab-shapes.md) | Check MATLAB shape and precision before arithmetic | 32 |
| [P7-10](P7-10-julia-dispatch.md) | Verify Julia dispatch and array axes in a pinned environment | 34 |
| [P7-11](P7-11-wolfram-rules.md) | Preserve Wolfram evaluation order and exact arithmetic | 35 |
| [P7-12](P7-12-ghc-warnings.md) | Pin GHC language extensions and warning behavior | 37 |
| [P7-13](P7-13-ocaml-modules.md) | Protect OCaml module boundaries with variant tests | 38 |

## Offline retrieval check

Use the [manifest](manifest.json) as the ingestion list. This guide and the [query fixtures](acceptance.json) are supporting files. Run from the repository root using the project Python environment.

```powershell
python scripts/preview_knowledge_pack.py --pack knowledge/packs/phase-07 --check-acceptance knowledge/packs/phase-07/acceptance.json
```

A successful preview verifies lexical retrieval only. Record actual behavior separately against the target environment before accepting a deliverable.
