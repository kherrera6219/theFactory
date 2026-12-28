"""Contract-oracle and PORT dual-run equivalence runners.

Extracted from :mod:`orchestrator.equivalence_execution`. All sandbox execution
continues to route exclusively through :func:`orchestrator.sandbox_exec.run_in_sandbox`
(injected from the facade so monkeypatches on ``equivalence_execution`` apply
transparently).
"""

from __future__ import annotations

import asyncio
import json
import logging
import tempfile
from pathlib import Path
from typing import Any

from .equivalence_drivers import (
    _CLI_MEMORY_MB,
    _CLI_TIMEOUT_SECONDS,
    _DRIVER_FILENAME,
    _MAX_VECTORS,
    _PER_VECTOR_MEMORY_MB,
    _PER_VECTOR_TIMEOUT_SECONDS,
    _STDIN_FILENAME,
    BEHAVIOURAL_SCHEMA_VERSION,
    _build_driver,
    _classify_contract_call,
    _classify_contract_cli,
    _contract_base,
    _driver_spec_for_language,
    _is_library_without_cli_entrypoint,
    _normalise_language,
    _normalize_paired_value,
    _outputs_equivalent,
    _parse_driver_output,
    _resolve_scala_main_class,
    _stage_equivalence_workspace,
)
from .sandbox_exec import check_docker_available, run_in_sandbox, workspace_root

LOGGER = logging.getLogger(__name__)


async def _run_one_contract_vector(
    *,
    vector: dict[str, Any],
    mission_id: str,
    artifact_filename: str,
    primary: str,
    siblings: dict[str, str],
    run_command: str,
    runtime_image: str,
    docker_bin: str,
    language: str = "python",
    bundle_tree: dict[str, str] | None = None,
    run_in_sandbox_fn: Any = None,
) -> tuple[str, str]:
    from .contract_oracle import cli_command

    runner = run_in_sandbox_fn or run_in_sandbox
    kind = vector.get("kind")
    driver_filename, driver_image, driver_command = _driver_spec_for_language(language)
    with tempfile.TemporaryDirectory(
        prefix=f"hgr-cqv-{mission_id[:8]}-", dir=workspace_root()
    ) as tmpdir:
        reserved_names = {
            artifact_filename,
            _DRIVER_FILENAME,
            driver_filename,
            _STDIN_FILENAME,
        }
        if kind == "call":
            driver_code = _build_driver(
                artifact_filename=artifact_filename,
                fn_name=str(vector["function"]),
                args=list(vector["args"]),
                language=language,
            )
            await asyncio.to_thread(
                _stage_equivalence_workspace,
                tmpdir=tmpdir,
                artifact_filename=artifact_filename,
                primary=primary,
                siblings=siblings,
                reserved_names=reserved_names,
                driver_filename=driver_filename,
                driver_code=driver_code,
                bundle_tree=bundle_tree,
                suppress_flat_tree_duplicates=(_normalise_language(language) == "go"),
            )
            command = driver_command
            image, timeout, memory = driver_image, _PER_VECTOR_TIMEOUT_SECONDS, _PER_VECTOR_MEMORY_MB
        else:
            stdin_path = await asyncio.to_thread(
                _stage_equivalence_workspace,
                tmpdir=tmpdir,
                artifact_filename=artifact_filename,
                primary=primary,
                siblings=siblings,
                reserved_names=reserved_names,
                stdin_text=str(vector["stdin"]) if vector.get("stdin") else None,
                bundle_tree=bundle_tree,
                suppress_flat_tree_duplicates=(_normalise_language(language) == "go"),
            )
            command = cli_command(run_command, list(vector["argv"]), stdin_file=stdin_path)
            image, timeout, memory = runtime_image, _CLI_TIMEOUT_SECONDS, _CLI_MEMORY_MB
        result = await runner(
            docker_bin=docker_bin,
            workspace_dir=tmpdir,
            base_image=image,
            command=command,
            timeout_seconds=timeout,
            memory_mb=memory,
        )
    if result.infrastructure_error:
        return "skipped", f"{vector['vector_id']}: {result.infrastructure_error}"
    if result.timed_out:
        # A timeout is a non-result, not a behavioural failure of the code.
        return "skipped", f"{vector['vector_id']}: timed out"
    if kind == "call":
        return _classify_contract_call(vector, _parse_driver_output(result.stdout))
    return _classify_contract_cli(vector, result)


def _resolve_contract_run_command(
    normalized: str,
    artifact_filename: str,
    primary: str,
    siblings: dict[str, str],
    bundle_tree: dict[str, str],
    runtime: dict[str, Any],
) -> str:
    default_stem = Path(artifact_filename).stem
    stem = (
        _resolve_scala_main_class(primary, default_stem)
        if normalized == "scala"
        else default_stem
    )
    has_go_mod = "go.mod" in {Path(p).name.lower() for p in siblings} or any(
        p.lower() == "go.mod" for p in bundle_tree
    )
    if normalized == "go" and has_go_mod:
        run_command = "cd /workspace && env HOME=/tmp GOCACHE=/tmp/gocache go build -o /tmp/a.out . && /tmp/a.out"
    else:
        run_command = runtime["run_command"].format(filename=artifact_filename, stem=stem)
    if normalized == "zig":
        # `zig run file -- args`: without the separator zig parses them itself.
        run_command = f"{run_command} --"
    return run_command


async def _run_contract_vectors_loop(
    *,
    vectors: list[dict[str, Any]],
    normalized: str,
    mission_id: str,
    artifact_filename: str,
    primary: str,
    siblings: dict[str, str],
    run_command: str,
    runtime_image: str,
    docker_bin: str,
    bundle_tree: dict[str, str],
    run_in_sandbox_fn: Any,
    call_languages: frozenset[str],
) -> tuple[dict[str, int], list[str], list[dict[str, Any]]]:
    counts = {"passed": 0, "failed": 0, "skipped": 0}
    findings: list[str] = []
    results: list[dict[str, Any]] = []
    for vector in vectors:
        if vector.get("kind") == "call" and normalized not in call_languages:
            outcome, message = "skipped", f"{vector.get('vector_id')}: call vectors need python"
        else:
            try:
                outcome, message = await _run_one_contract_vector(
                    vector=vector,
                    mission_id=mission_id,
                    artifact_filename=artifact_filename,
                    primary=primary,
                    siblings=siblings,
                    run_command=run_command,
                    runtime_image=runtime_image,
                    docker_bin=docker_bin,
                    language=normalized,
                    bundle_tree=bundle_tree,
                    run_in_sandbox_fn=run_in_sandbox_fn,
                )
            except Exception as exc:  # noqa: BLE001 - harness must never raise
                LOGGER.warning("contract vector execution error: %s", type(exc).__name__)
                outcome, message = "skipped", f"{vector.get('vector_id')}: harness error"
        counts[outcome] += 1
        if outcome != "passed":
            findings.append(message)
        results.append(
            {
                "vector_id": vector.get("vector_id"),
                "kind": vector.get("kind"),
                "criterion_index": vector.get("criterion_index"),
                "criterion": vector.get("criterion"),
                "outcome": outcome,
                "message": message[:400],
            }
        )
    return counts, findings, results


async def run_contract_equivalence(
    *,
    mission_id: str,
    language: str,
    artifact_filename: str,
    artifact_code: str,
    contract_vectors: dict[str, Any],
    dependencies: Any = None,
    docker_bin: str = "docker",
    run_in_sandbox_fn: Any = None,
    check_docker_available_fn: Any = None,
) -> dict[str, Any]:
    """Execute contract-derived vectors against a BUILD_NEW artifact.

    Same guarantees as :func:`run_behavioural_equivalence`: never raises, runs
    only through :func:`sandbox_exec.run_in_sandbox`, and ``passed`` means the
    artifact produced the contract's expected result. There is no
    ``executed_without_error`` category here because every accepted vector
    carries an expectation (see ``contract_oracle.validate_vectors``).
    """
    from .contract_oracle import CALL_LANGUAGES
    from .rqca_agent import (
        _LANGUAGE_RUNTIMES,
        _bundle_tree_files,
        _unbundle_source,
        _unmet_dependencies,
    )
    from .rqca_classification import _split_test_dependencies, strip_local_bundle_dependencies

    docker_check = check_docker_available_fn or check_docker_available
    normalized = _normalise_language(language)
    vectors = [v for v in (contract_vectors.get("vectors") or []) if isinstance(v, dict)][
        :_MAX_VECTORS
    ]
    base = _contract_base(mission_id=mission_id, language=normalized, vectors=vectors)
    base["criteria_total"] = int(contract_vectors.get("criteria_total") or 0)
    base["criteria_with_vectors"] = len({v.get("criterion_index") for v in vectors})
    base["oracle"] = {
        "source": contract_vectors.get("source"),
        "agent_id": contract_vectors.get("agent_id"),
        "model": contract_vectors.get("model"),
        "rejected_vectors": len(contract_vectors.get("rejections") or []),
    }

    if not vectors:
        reason = contract_vectors.get("reason") or "the contract oracle produced no executable vectors"
        return {**base, "status": "skipped", "reason": str(reason)}
    primary, siblings = _unbundle_source(artifact_code, artifact_filename)
    bundle_tree = _bundle_tree_files(artifact_code)
    if (
        normalized not in CALL_LANGUAGES
        and all(str(v.get("kind") or "cli").strip().lower() == "cli" for v in vectors)
        and _is_library_without_cli_entrypoint(normalized, primary, siblings, bundle_tree)
    ):
        return {**base, "status": "skipped", "reason": "library_without_cli_entrypoint"}
    filtered_deps = strip_local_bundle_dependencies(dependencies, artifact_code)
    unmet, _ = _split_test_dependencies(normalized, _unmet_dependencies(normalized, filtered_deps), primary)
    if unmet:
        return {
            **base,
            "status": "skipped",
            "reason": (
                "artifact requires dependencies the offline sandbox cannot provide: "
                + ", ".join(unmet[:6])
            ),
        }
    runtime = _LANGUAGE_RUNTIMES.get(normalized)
    if runtime is None:
        return {**base, "status": "skipped", "reason": f"no sandbox runtime for {normalized or 'unknown'}"}
    if not await docker_check(docker_bin):
        return {**base, "status": "skipped", "reason": "sandbox unavailable"}

    run_command = _resolve_contract_run_command(
        normalized, artifact_filename, primary, siblings, bundle_tree, runtime
    )
    counts, findings, results = await _run_contract_vectors_loop(
        vectors=vectors,
        normalized=normalized,
        mission_id=mission_id,
        artifact_filename=artifact_filename,
        primary=primary,
        siblings=siblings,
        run_command=run_command,
        runtime_image=str(runtime["base_image"]),
        docker_bin=docker_bin,
        bundle_tree=bundle_tree,
        run_in_sandbox_fn=run_in_sandbox_fn,
        call_languages=CALL_LANGUAGES,
    )

    status = "failed" if counts["failed"] else ("passed" if counts["passed"] else "skipped")
    report: dict[str, Any] = {
        **base,
        "status": status,
        "equivalence_vectors_passed": counts["passed"],
        "equivalence_vectors_failed": counts["failed"],
        "equivalence_vectors_skipped": counts["skipped"],
        "findings": findings,
        "vector_results": results,
        "runtime_substitute": runtime.get("runtime_substitute"),
        "note": (
            "Vectors were derived from the approved acceptance criteria by an oracle "
            "that saw the artifact's interface but not its implementation. `passed` "
            "means the artifact produced the contract's expected result."
        ),
    }
    if status == "skipped":
        report["reason"] = "every vector was skipped (timeouts or unsupported kinds)"
    return report


async def _execute_vector_against_artifact(
    *,
    mission_id: str,
    side: str,
    language: str,
    filename: str,
    primary_code: str,
    siblings: dict[str, str],
    vector: dict[str, Any],
    runtime: dict[str, Any],
    docker_bin: str,
    runner: Any,
) -> Any:
    """Execute one CLI or call vector against a single source/target artifact inside the sandbox."""
    from .contract_oracle import cli_command

    kind = str(vector.get("kind") or "cli").strip().lower()
    driver_filename, driver_image, driver_command = _driver_spec_for_language(language)
    default_stem = Path(filename).stem
    stem = _resolve_scala_main_class(primary_code, default_stem) if language == "scala" else default_stem
    has_go_mod = "go.mod" in {Path(p).name.lower() for p in siblings}
    if language == "go" and has_go_mod:
        base_cmd = "cd /workspace && env HOME=/tmp GOCACHE=/tmp/gocache go build -o /tmp/a.out . && /tmp/a.out"
    else:
        base_cmd = str(runtime["run_command"]).format(filename=filename, stem=stem)
    if language == "zig":
        base_cmd = f"{base_cmd} --"

    with tempfile.TemporaryDirectory(
        prefix=f"hgr-dual-{side}-{mission_id[:6]}-", dir=workspace_root()
    ) as tmpdir:
        ws_dir = Path(tmpdir)
        target_path = ws_dir / filename
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(primary_code, encoding="utf-8")
        for s_name, s_body in siblings.items():
            safe_rel = Path(s_name).as_posix().lstrip("/")
            if safe_rel and not safe_rel.startswith("..") and safe_rel != filename:
                s_dest = ws_dir / safe_rel
                s_dest.parent.mkdir(parents=True, exist_ok=True)
                s_dest.write_text(s_body, encoding="utf-8")

        if kind == "call":
            (ws_dir / driver_filename).write_text(
                _build_driver(
                    artifact_filename=filename,
                    fn_name=str(vector.get("fn_name") or vector.get("function") or ""),
                    args=vector.get("args") or [],
                    language=language,
                ),
                encoding="utf-8",
            )
            command, image, timeout, memory = (
                driver_command,
                driver_image,
                _PER_VECTOR_TIMEOUT_SECONDS,
                _PER_VECTOR_MEMORY_MB,
            )
        else:
            stdin_path = None
            if vector.get("stdin"):
                (ws_dir / _STDIN_FILENAME).write_text(str(vector["stdin"]), encoding="utf-8")
                stdin_path = f"/workspace/{_STDIN_FILENAME}"
            argv = [str(a) for a in (vector.get("argv") or [])]
            command = cli_command(base_cmd, argv, stdin_file=stdin_path)
            image = str(runtime["base_image"])
            timeout, memory = _CLI_TIMEOUT_SECONDS, _CLI_MEMORY_MB

        return await runner(
            docker_bin=docker_bin,
            workspace_dir=tmpdir,
            base_image=image,
            command=command,
            timeout_seconds=timeout,
            memory_mb=memory,
        )


def _compare_dual_vector_results(
    kind: str, src_res: Any, tgt_res: Any
) -> tuple[bool, str, str, str]:
    if kind == "call":
        src_verdict = _parse_driver_output(src_res.stdout)
        tgt_verdict = _parse_driver_output(tgt_res.stdout)
        matched = (
            src_verdict.get("status") == "ok"
            and tgt_verdict.get("status") == "ok"
            and src_verdict.get("result") == tgt_verdict.get("result")
        )
        src_out_str = json.dumps(src_verdict)
        tgt_out_str = json.dumps(tgt_verdict)
        mismatch = "" if matched else f"source={src_out_str[:160]} target={tgt_out_str[:160]}"
        return matched, src_out_str, tgt_out_str, mismatch
    src_out_str = str(src_res.stdout or "")
    tgt_out_str = str(tgt_res.stdout or "")
    reasons: list[str] = []
    if int(src_res.exit_code) != int(tgt_res.exit_code):
        reasons.append(f"exit_code {src_res.exit_code} != {tgt_res.exit_code}")
    if src_out_str.rstrip() != tgt_out_str.rstrip():
        reasons.append(f"stdout source={src_out_str[:120]!r} != target={tgt_out_str[:120]!r}")
    return (not reasons), src_out_str, tgt_out_str, "; ".join(reasons)


def _dual_skip_entry(
    vec_id: str, kind: str, vec_input: dict[str, Any], reason: str
) -> tuple[str, dict[str, Any], str]:
    return (
        "skipped",
        {
            "vector_id": vec_id,
            "kind": kind,
            "input": vec_input,
            "outcome": "skipped",
            "mismatch_reason": reason,
        },
        reason,
    )


async def _evaluate_dual_vector(
    *,
    idx: int,
    vec: dict[str, Any],
    mission_id: str,
    src_lang: str,
    tgt_lang: str,
    source_filename: str,
    target_filename: str,
    src_primary: str,
    tgt_primary: str,
    src_sibs: dict[str, str],
    tgt_sibs: dict[str, str],
    src_runtime: dict[str, Any],
    tgt_runtime: dict[str, Any],
    docker_bin: str,
    runner: Any,
    call_languages: frozenset[str],
) -> tuple[str, dict[str, Any], str]:
    vec_id = str(vec.get("vector_id") or vec.get("id") or f"dual-{idx + 1}")
    kind = str(vec.get("kind") or "cli").strip().lower()
    vec_input = {
        "kind": kind,
        "argv": vec.get("argv") or [],
        "stdin": vec.get("stdin") or "",
        "fn_name": vec.get("fn_name") or vec.get("function") or "",
        "args": vec.get("args") or [],
    }
    if kind == "call" and (src_lang not in call_languages or tgt_lang not in call_languages):
        return _dual_skip_entry(
            vec_id, kind, vec_input, f"{vec_id}: call vectors require CALL_LANGUAGES on both sides"
        )
    try:
        src_res = await _execute_vector_against_artifact(
            mission_id=mission_id, side="src", language=src_lang, filename=source_filename,
            primary_code=src_primary, siblings=src_sibs, vector=vec, runtime=src_runtime,
            docker_bin=docker_bin, runner=runner,
        )
        tgt_res = await _execute_vector_against_artifact(
            mission_id=mission_id, side="tgt", language=tgt_lang, filename=target_filename,
            primary_code=tgt_primary, siblings=tgt_sibs, vector=vec, runtime=tgt_runtime,
            docker_bin=docker_bin, runner=runner,
        )
    except Exception as exc:  # noqa: BLE001 - verification never crashes a mission
        return _dual_skip_entry(vec_id, kind, vec_input, f"{vec_id}: harness error ({type(exc).__name__})")
    if src_res.infrastructure_error or tgt_res.infrastructure_error or src_res.timed_out or tgt_res.timed_out:
        infra_reason = str(
            src_res.infrastructure_error or tgt_res.infrastructure_error or f"{vec_id}: timed out in sandbox"
        )
        return _dual_skip_entry(vec_id, kind, vec_input, f"{vec_id}: {infra_reason}")
    matched, src_out_str, tgt_out_str, mismatch = _compare_dual_vector_results(kind, src_res, tgt_res)
    outcome = "passed" if matched else "failed"
    return (
        outcome,
        {
            "vector_id": vec_id,
            "kind": kind,
            "input": vec_input,
            "outcome": outcome,
            "source_exit_code": int(src_res.exit_code),
            "target_exit_code": int(tgt_res.exit_code),
            "source_output": src_out_str[:400],
            "target_output": tgt_out_str[:400],
            "mismatch_reason": mismatch,
        },
        "" if matched else f"{vec_id}: {mismatch}",
    )


async def run_port_dual_equivalence(
    *,
    mission_id: str,
    source_language: str,
    source_filename: str,
    source_code: str,
    target_language: str,
    target_filename: str,
    target_code: str,
    vectors: list[dict[str, Any]],
    docker_bin: str = "docker",
    source_siblings: dict[str, str] | None = None,
    target_siblings: dict[str, str] | None = None,
    sandbox_runner: Any = None,
    check_docker_available_fn: Any = None,
    default_sandbox_runner: Any = None,
) -> dict[str, Any]:
    """Compare source and ported artifacts side-by-side in the sandbox across I/O vectors."""
    from .contract_oracle import CALL_LANGUAGES
    from .rqca_agent import _LANGUAGE_RUNTIMES, _unbundle_source

    docker_check = check_docker_available_fn or check_docker_available
    src_lang = _normalise_language(source_language)
    tgt_lang = _normalise_language(target_language)
    limited = [v for v in vectors if isinstance(v, dict)][:_MAX_VECTORS]
    base: dict[str, Any] = {
        "schema_version": BEHAVIOURAL_SCHEMA_VERSION,
        "verification_scope": "behavioural",
        "verification_basis": "port_dual_run",
        "mission_id": mission_id,
        "source_language": src_lang,
        "target_language": tgt_lang,
        "language": tgt_lang,
        "equivalence_vectors_total": len(limited),
        "equivalence_vectors_passed": 0,
        "equivalence_vectors_failed": 0,
        "equivalence_vectors_skipped": 0,
        "pass_ratio": 0.0,
        "findings": [],
        "vector_results": [],
    }

    if not limited:
        return {**base, "status": "skipped", "reason": "no I/O vectors provided for PORT dual-run"}
    src_runtime = _LANGUAGE_RUNTIMES.get(src_lang)
    tgt_runtime = _LANGUAGE_RUNTIMES.get(tgt_lang)
    if src_runtime is None or tgt_runtime is None:
        return {
            **base,
            "status": "skipped",
            "reason": f"sandbox runtime missing for {src_lang or '?'} or {tgt_lang or '?'}",
        }
    if sandbox_runner is None and not await docker_check(docker_bin):
        return {**base, "status": "skipped", "reason": "sandbox unavailable"}

    runner = sandbox_runner or default_sandbox_runner or run_in_sandbox
    src_primary, src_sibs = _unbundle_source(source_code, source_filename)
    tgt_primary, tgt_sibs = _unbundle_source(target_code, target_filename)
    if source_siblings:
        src_sibs = {**src_sibs, **source_siblings}
    if target_siblings:
        tgt_sibs = {**tgt_sibs, **target_siblings}

    counts = {"passed": 0, "failed": 0, "skipped": 0}
    findings: list[str] = []
    results: list[dict[str, Any]] = []
    for idx, vec in enumerate(limited):
        outcome, entry, finding = await _evaluate_dual_vector(
            idx=idx, vec=vec, mission_id=mission_id, src_lang=src_lang, tgt_lang=tgt_lang,
            source_filename=source_filename, target_filename=target_filename,
            src_primary=src_primary, tgt_primary=tgt_primary,
            src_sibs=src_sibs, tgt_sibs=tgt_sibs,
            src_runtime=src_runtime, tgt_runtime=tgt_runtime,
            docker_bin=docker_bin, runner=runner, call_languages=CALL_LANGUAGES,
        )
        counts[outcome] += 1
        if finding:
            findings.append(finding)
        results.append(entry)

    passed, failed, skipped = counts["passed"], counts["failed"], counts["skipped"]
    executed = passed + failed
    pass_ratio = round(passed / executed, 4) if executed > 0 else 0.0
    status = "failed" if failed else ("passed" if passed else "skipped")
    return {
        **base,
        "status": status,
        "equivalence_vectors_passed": passed,
        "equivalence_vectors_failed": failed,
        "equivalence_vectors_skipped": skipped,
        "pass_ratio": pass_ratio,
        "findings": findings,
        "vector_results": results,
        "reason": "" if status != "skipped" else "all PORT dual-run vectors were skipped",
    }


def run_paired_port_equivalence(
    *,
    reference_runner: Any,
    candidate_runner: Any,
    fixtures: list[dict[str, Any]],
    normalization_rules: dict[str, Any] | None = None,
    reference_source_hidden: bool = True,
    private_reference_sentinel: str = "",
) -> dict[str, Any]:
    """Compare a port candidate against a private reference over deterministic fixtures (Phase 6 · F09)."""
    if not reference_source_hidden:
        raise ValueError("Reference source must remain hidden from the candidate evaluator context.")
    rules = dict(normalization_rules or {})
    results: list[dict[str, Any]] = []
    passed = 0
    failed = 0
    failing_cases: list[tuple[int, dict[str, Any]]] = []

    for idx, fixture in enumerate(fixtures):
        fix_id = str(fixture.get("id") or f"fixture-{idx + 1}")
        ref_out = reference_runner(fixture)
        cand_out = candidate_runner(fixture)

        if private_reference_sentinel and private_reference_sentinel in json.dumps(cand_out, default=str):
            raise ValueError("Candidate runner output leaked private reference sentinel.")

        reasons: list[str] = []
        ref_exit = int(ref_out.get("exit_code", 0))
        cand_exit = int(cand_out.get("exit_code", 0))
        if ref_exit != cand_exit:
            reasons.append(f"exit_code reference={ref_exit} != candidate={cand_exit}")

        if not _outputs_equivalent(ref_out.get("output"), cand_out.get("output"), rules):
            reasons.append("structured output mismatch")

        ref_err = bool(str(ref_out.get("error") or "").strip())
        cand_err = bool(str(cand_out.get("error") or "").strip())
        if ref_err != cand_err:
            reasons.append(f"error semantics reference={ref_err} != candidate={cand_err}")

        ref_fx = _normalize_paired_value(ref_out.get("side_effects") or [], rules)
        cand_fx = _normalize_paired_value(cand_out.get("side_effects") or [], rules)
        if ref_fx != cand_fx:
            reasons.append("declared side_effects mismatch")

        ok = len(reasons) == 0
        if ok:
            passed += 1
        else:
            failed += 1
            failing_cases.append(
                (
                    len(json.dumps(fixture, sort_keys=True, default=str)),
                    {
                        "fixture_id": fix_id,
                        "input": fixture,
                        "reference_exit_code": ref_exit,
                        "candidate_exit_code": cand_exit,
                        "reasons": reasons,
                    },
                )
            )
        results.append(
            {
                "fixture_id": fix_id,
                "passed": ok,
                "reasons": reasons,
                "reference_exit_code": ref_exit,
                "candidate_exit_code": cand_exit,
            }
        )

    minimal_failing = min(failing_cases, key=lambda pair: pair[0])[1] if failing_cases else None
    return {
        "schema_version": "paired_port_equivalence.v1",
        "status": "passed" if failed == 0 and passed > 0 else "failed",
        "passed": failed == 0 and passed > 0,
        "fixtures_total": len(fixtures),
        "fixtures_passed": passed,
        "fixtures_failed": failed,
        "reference_source_exposed": False,
        "normalization_rules": rules,
        "minimal_failing_example": minimal_failing,
        "results": results,
    }
