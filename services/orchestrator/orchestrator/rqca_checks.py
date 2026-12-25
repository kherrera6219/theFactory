"""Browser smoke and TypeScript compile-check pre-gates for RQCA."""

from __future__ import annotations

import shlex
from typing import Any

from .rqca_sandbox_commands import (
    _BROWSER_SMOKE_COMMAND,
    _BROWSER_SMOKE_LANGUAGES,
    _BROWSER_SMOKE_UNSUPPORTED_EXIT,
    _TS_COMPILE_CHECK_COMMAND,
    _browser_page_in_bundle,
    _bundle_tree_files,
    _parse_browser_smoke_result,
    _unbundle_source,
)


def _rqca() -> Any:
    """Resolve the live ``rqca_agent`` facade module so test monkeypatches apply."""
    from . import rqca_agent  # noqa: PLC0415

    return rqca_agent


async def _maybe_browser_smoke(
    *,
    mission_id: str,
    generated_output: dict[str, Any],
    language: str,
    settings: Any,
) -> dict[str, Any] | None:
    """Run the deterministic jsdom smoke check for a browser-app bundle.

    Returns ``None`` when it does not apply or could not run (no page, not
    JS/TS, no Docker, sandbox infrastructure error, ES modules); otherwise a
    runtime-QC report whose verdict is the smoke verdict.
    """
    facade = _rqca()
    normalized_language = str(language or generated_output.get("language") or "").lower()
    if normalized_language not in _BROWSER_SMOKE_LANGUAGES:
        return None
    bundle = str(generated_output.get("generated_code") or "")
    page = _browser_page_in_bundle(bundle)
    if page is None:
        return None
    docker_bin = str(getattr(settings, "docker_bin", "docker") or "docker")
    if not await facade._check_docker_available(docker_bin):
        return None
    filename = str(generated_output.get("filename") or f"output.{normalized_language}")
    code, bundle_siblings = _unbundle_source(bundle, filename)
    smoke_manifest: dict[str, Any] = {
        "base_image": facade._BROWSER_SMOKE_IMAGE,
        "run_command": _BROWSER_SMOKE_COMMAND.format(page=shlex.quote(page)),
        "verified_scope": "browser-smoke",
    }
    if isinstance(generated_output.get("provisioning_manifest"), dict):
        smoke_manifest["provisioning_manifest"] = generated_output["provisioning_manifest"]
    raw = await facade._execute_in_sandbox(
        docker_bin=docker_bin,
        mission_id=mission_id,
        filename=filename,
        code=code,
        test_code="",
        testdata_manifest=smoke_manifest,
        language=normalized_language,
        settings=settings,
        bundle_siblings=bundle_siblings,
        bundle_tree=_bundle_tree_files(bundle),
    )
    if raw.get("execution_type") != "docker_live":
        return None
    exit_code = raw.get("exit_code")
    if exit_code == _BROWSER_SMOKE_UNSUPPORTED_EXIT:
        return None
    # The generic verdict reads an argument-less launch as "not exercised"
    # (DRY_RUN); the smoke script's own exit code is the verdict here.
    verdict = "PASS" if exit_code == 0 and raw.get("verdict") != "TIMEOUT" else "FAIL"
    return {
        **raw,
        "verdict": verdict,
        "passed": verdict == "PASS",
        "verified_scope": "browser-smoke",
        "verified_scope_detail": "browser_smoke",
        "not_exercised_note": None,
        "browser_page": page,
        "browser_smoke": _parse_browser_smoke_result(str(raw.get("stdout_preview") or "")),
    }


async def run_typescript_compile_check(
    *,
    mission_id: str,
    generated_output: dict[str, Any],
    language: str,
    settings: Any,
    testdata_manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Run ``tsc --noEmit`` and always return an explicit status: PASS, FAIL, BLOCKED, or NOT_EXECUTED."""
    facade = _rqca()
    normalized_language = str(language or generated_output.get("language") or "").lower()
    if normalized_language != "typescript":
        return {"status": "NOT_EXECUTED", "reason": "non_typescript_target", "execution_type": "not_run"}
    if facade._vendored_test_runtime("typescript", settings) is None:
        return {"status": "NOT_EXECUTED", "reason": "typescript_runtime_unavailable", "execution_type": "not_run"}
    bundle = str(generated_output.get("generated_code") or "")
    bundle_tree = _bundle_tree_files(bundle)
    ts_files = [p for p in bundle_tree if p.lower().endswith((".ts", ".tsx"))]
    if len(ts_files) <= 1 and "tsconfig.json" not in bundle_tree:
        return {"status": "NOT_EXECUTED", "reason": "insufficient_typescript_files", "execution_type": "not_run"}
    docker_bin = str(getattr(settings, "docker_bin", "docker") or "docker")
    if not await facade._check_docker_available(docker_bin):
        return {"status": "BLOCKED", "reason": "docker_unavailable", "execution_type": "docker_unavailable"}
    filename = str(generated_output.get("filename") or "output.ts")
    code, bundle_siblings = _unbundle_source(bundle, filename)
    ts_manifest: dict[str, Any] = {
        "base_image": facade._BROWSER_SMOKE_IMAGE,
        "run_command": _TS_COMPILE_CHECK_COMMAND,
        "verified_scope": "typescript-typecheck",
    }
    prov = (
        testdata_manifest.get("provisioning_manifest")
        if isinstance(testdata_manifest, dict)
        and isinstance(testdata_manifest.get("provisioning_manifest"), dict)
        else (
            generated_output.get("provisioning_manifest")
            if isinstance(generated_output.get("provisioning_manifest"), dict)
            else None
        )
    )
    if prov is not None:
        ts_manifest["provisioning_manifest"] = prov
    raw = await facade._execute_in_sandbox(
        docker_bin=docker_bin,
        mission_id=mission_id,
        filename=filename,
        code=code,
        test_code="",
        testdata_manifest=ts_manifest,
        language="typescript",
        settings=settings,
        bundle_siblings=bundle_siblings,
        bundle_tree=bundle_tree,
    )
    if raw.get("execution_type") != "docker_live":
        return {
            **raw,
            "status": "BLOCKED",
            "reason": f"non_live_execution:{raw.get('execution_type') or 'unknown'}",
        }
    stubbed = raw.get("external_deps_stubbed")
    has_stubs = isinstance(stubbed, list) and bool(stubbed)
    exit_code = raw.get("exit_code")
    passed = exit_code == 0 and raw.get("verdict") != "TIMEOUT"
    return {
        **raw,
        "status": "PASS" if passed else "FAIL",
        "verdict": "PASS" if passed else "FAIL",
        "passed": passed,
        "verified_scope": "typescript-typecheck",
        "verified_scope_detail": (
            "typecheck_with_external_stubs" if has_stubs else "typecheck"
        ),
        "not_exercised_note": (
            f"External packages stubbed for offline typecheck ({', '.join(stubbed)}); "
            "runtime compatibility of stubbed packages is not proven here."
            if has_stubs
            else None
        ),
    }


async def _maybe_typescript_compile_check(
    *,
    mission_id: str,
    generated_output: dict[str, Any],
    language: str,
    settings: Any,
    testdata_manifest: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Short-circuit helper for ``run_runtime_qc``: returns a report dict only on FAIL."""
    result: dict[str, Any] = await _rqca().run_typescript_compile_check(
        mission_id=mission_id,
        generated_output=generated_output,
        language=language,
        settings=settings,
        testdata_manifest=testdata_manifest,
    )
    if result.get("status") != "FAIL":
        return None
    return result
