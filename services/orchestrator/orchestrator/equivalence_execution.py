"""Behavioural equivalence verification by execution (UPG-50/51/52).

``equivalence_verifier.py`` answers *does the artifact match its contract*
(format, declared language, acceptance-criteria keywords). That is
``verification_scope: "correctness"`` and it is genuinely useful, but it is not
what the word "verification" promises: an artifact can conform to every contract
term and still compute the wrong answer.

This module adds the missing half. It takes the equivalence vectors Phase 4
attached to the mission's Refined-IR, invokes the generated artifact with each
vector's arguments inside the **shared hardened sandbox**, and records how many
produced a usable result. That is
``verification_scope: "behavioural"``.

Three deliberate limits, so the report cannot overclaim:

1. **Execution is gated** on ``mission_equivalence_python_execution_enabled``,
   which defaults ``false``. Flag off ⇒ the equivalence report is byte-identical
   to before this module existed.
2. **Only vectors marked executable are run.** Phase 4 tags a vector
   ``out.executable = false`` when no real signature was recovered; running those
   would mean inventing an invocation.
3. **A vector with no recorded expectation is a *smoke* result, not a pass.**
   Phase 4 deliberately leaves ``out.expected = null`` because the expected
   output is unknowable without execution. Counting "it ran without crashing" as
   equivalence would recreate exactly the "check that can never fail" problem
   this phase exists to remove — so those are reported separately as
   ``executed_without_error`` and are **not** counted as ``passed``.

Security: every vector argument and every artifact is attacker-influenced.
Nothing here builds its own container invocation — see
:mod:`orchestrator.sandbox_exec`.

Implementation split across :mod:`orchestrator.equivalence_drivers` (driver
builders, classifiers, staging) and
:mod:`orchestrator.equivalence_contract_runner` (contract-oracle & PORT dual-run
runners). This module re-exports the complete public and test surface and keeps
``run_in_sandbox`` directly bound to :func:`orchestrator.sandbox_exec.run_in_sandbox`.
"""

from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Any

from .equivalence_contract_runner import (
    _execute_vector_against_artifact,  # noqa: F401
    run_paired_port_equivalence,  # noqa: F401
)
from .equivalence_contract_runner import (
    _run_one_contract_vector as _run_one_contract_vector_impl,
)
from .equivalence_contract_runner import (
    run_contract_equivalence as _run_contract_equivalence_impl,
)
from .equivalence_contract_runner import (
    run_port_dual_equivalence as _run_port_dual_equivalence_impl,
)
from .equivalence_drivers import (  # noqa: F401
    _CLI_MEMORY_MB,
    _CLI_TIMEOUT_SECONDS,
    _DEFAULT_IMAGE,
    _DRIVER_FILENAME,
    _MAX_VECTORS,
    _PER_VECTOR_MEMORY_MB,
    _PER_VECTOR_TIMEOUT_SECONDS,
    _STDIN_FILENAME,
    _TEST_FILE_SUFFIXES,
    _TEST_PATH_MARKERS,
    BEHAVIOURAL_SCHEMA_VERSION,
    SUPPORTED_LANGUAGES,
    _build_driver,
    _build_js_ts_driver,
    _classify,
    _classify_contract_call,
    _classify_contract_cli,
    _contract_base,
    _driver_spec_for_language,
    _is_library_without_cli_entrypoint,
    _is_test_source_path,
    _normalise_language,
    _normalize_paired_value,
    _outputs_equivalent,
    _parse_driver_output,
    _resolve_scala_main_class,
    _stage_equivalence_workspace,
    _vector_identity,
    collect_executable_vectors,
)
from .sandbox_exec import check_docker_available, run_in_sandbox, workspace_root

LOGGER = logging.getLogger(__name__)


async def run_behavioural_equivalence(
    *,
    mission_id: str,
    language: str,
    artifact_filename: str,
    artifact_code: str,
    rir_module: dict[str, Any],
    docker_bin: str = "docker",
) -> dict[str, Any]:
    """Execute the mission's equivalence vectors and return a behavioural report.

    Never raises: any failure to execute degrades to a recorded ``skipped``
    report. A verification step that can crash a mission is worse than one that
    reports honestly that it could not run.
    """
    normalized = _normalise_language(language)
    base = {
        "schema_version": BEHAVIOURAL_SCHEMA_VERSION,
        "verification_scope": "behavioural",
        "mission_id": mission_id,
        "language": normalized,
        "equivalence_vectors_passed": 0,
        "equivalence_vectors_total": 0,
        "equivalence_vectors_executed_without_error": 0,
        "equivalence_vectors_skipped": 0,
        "findings": [],
        "vector_results": [],
    }

    if normalized not in SUPPORTED_LANGUAGES:
        return {
            **base,
            "status": "skipped",
            "reason": f"behavioural execution not implemented for {normalized or 'unknown'}",
        }

    vectors = collect_executable_vectors(rir_module)
    base["equivalence_vectors_total"] = len(vectors)
    if not vectors:
        return {
            **base,
            "status": "skipped",
            "reason": "no executable equivalence vectors in the mission's Refined-IR",
        }

    if not await check_docker_available(docker_bin):
        return {
            **base,
            "status": "skipped",
            "reason": "docker unavailable — behavioural equivalence not executed",
        }

    passed = 0
    ran_clean = 0
    skipped = 0
    findings: list[str] = []
    results: list[dict[str, Any]] = []

    driver_filename, driver_image, driver_command = _driver_spec_for_language(normalized)

    for vector in vectors:
        try:
            with tempfile.TemporaryDirectory(
                prefix=f"hgr-eqv-{mission_id[:8]}-", dir=workspace_root()
            ) as tmpdir:
                workspace = Path(tmpdir)
                (workspace / artifact_filename).write_text(artifact_code, encoding="utf-8")
                (workspace / driver_filename).write_text(
                    _build_driver(
                        artifact_filename=artifact_filename,
                        fn_name=vector["fn_name"],
                        args=vector["args"],
                        language=normalized,
                    ),
                    encoding="utf-8",
                )
                sandbox_result = await run_in_sandbox(
                    docker_bin=docker_bin,
                    workspace_dir=tmpdir,
                    base_image=driver_image,
                    command=driver_command,
                    timeout_seconds=_PER_VECTOR_TIMEOUT_SECONDS,
                    memory_mb=_PER_VECTOR_MEMORY_MB,
                )
        except Exception as exc:  # noqa: BLE001 - harness must never raise
            LOGGER.warning("behavioural vector execution error: %s", type(exc).__name__)
            skipped += 1
            results.append(
                {**_vector_identity(vector), "outcome": "skipped", "message": str(exc)[:200]}
            )
            continue

        if sandbox_result.infrastructure_error or sandbox_result.timed_out:
            # A timeout or harness failure is a non-result, not a behavioural
            # failure of the code.
            skipped += 1
            message = f"{vector['fn_name']}[{vector['case']}]: timed out"
            findings.append(message)
            results.append(
                {**_vector_identity(vector), "outcome": "skipped", "message": message}
            )
            continue

        verdict = _parse_driver_output(sandbox_result.stdout)
        outcome, message = _classify(vector, verdict)
        if outcome == "passed":
            passed += 1
        elif outcome == "executed_without_error":
            ran_clean += 1
        elif outcome == "skipped":
            skipped += 1
        else:
            findings.append(message)
        results.append({**_vector_identity(vector), "outcome": outcome, "message": message})

    executed = len(vectors) - skipped
    failed = executed - passed - ran_clean
    return {
        **base,
        "status": "failed" if failed else "passed",
        "equivalence_vectors_passed": passed,
        "equivalence_vectors_executed_without_error": ran_clean,
        "equivalence_vectors_skipped": skipped,
        "equivalence_vectors_failed": failed,
        "findings": findings,
        "vector_results": results,
        # Stated explicitly so a reader cannot mistake smoke coverage for
        # verified equivalence.
        "note": (
            "`passed` counts only vectors with a recorded expected output that "
            "the artifact matched. `executed_without_error` means the function "
            "ran on those inputs — evidence of executability, not correctness."
        ),
    }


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
) -> tuple[str, str]:
    return await _run_one_contract_vector_impl(
        vector=vector,
        mission_id=mission_id,
        artifact_filename=artifact_filename,
        primary=primary,
        siblings=siblings,
        run_command=run_command,
        runtime_image=runtime_image,
        docker_bin=docker_bin,
        language=language,
        bundle_tree=bundle_tree,
        run_in_sandbox_fn=run_in_sandbox,
    )


async def run_contract_equivalence(
    *,
    mission_id: str,
    language: str,
    artifact_filename: str,
    artifact_code: str,
    contract_vectors: dict[str, Any],
    dependencies: Any = None,
    docker_bin: str = "docker",
) -> dict[str, Any]:
    """Execute contract-derived vectors against a BUILD_NEW artifact."""
    return await _run_contract_equivalence_impl(
        mission_id=mission_id,
        language=language,
        artifact_filename=artifact_filename,
        artifact_code=artifact_code,
        contract_vectors=contract_vectors,
        dependencies=dependencies,
        docker_bin=docker_bin,
        run_in_sandbox_fn=run_in_sandbox,
        check_docker_available_fn=check_docker_available,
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
) -> dict[str, Any]:
    """Compare source and ported artifacts side-by-side in the sandbox across I/O vectors."""
    return await _run_port_dual_equivalence_impl(
        mission_id=mission_id,
        source_language=source_language,
        source_filename=source_filename,
        source_code=source_code,
        target_language=target_language,
        target_filename=target_filename,
        target_code=target_code,
        vectors=vectors,
        docker_bin=docker_bin,
        source_siblings=source_siblings,
        target_siblings=target_siblings,
        sandbox_runner=sandbox_runner,
        check_docker_available_fn=check_docker_available,
        default_sandbox_runner=run_in_sandbox,
    )
