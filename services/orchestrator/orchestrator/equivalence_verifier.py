"""Deterministic equivalence verification for generated mission outputs.

Helper checks and metadata utilities live in
:mod:`orchestrator.equivalence_verifier_helpers` and are re-exported here.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

from .equivalence_verifier_helpers import (  # noqa: F401
    _CRITERION_STOPWORDS,
    _PYTHON_DISSIMILAR_LANGUAGES,
    _PYTHON_SIGNAL_MIN_MATCHES,
    _PYTHON_SIGNAL_PATTERNS,
    _accepted_languages,
    _check,
    _check_acceptance_criteria,
    _check_aim_consistency,
    _check_language_alignment,
    _check_language_content_signature,
    _criterion_keywords,
    _dict_value,
    _evidence_refs,
    _port_concept_coverage_checks,
    _risk_level,
    _string_list,
    _target_language,
)

EQUIVALENCE_REPORT_SCHEMA_VERSION = "equivalence_report.v1"
GENERATED_OUTPUT_ARTIFACT_TYPE = "generated_code"

# Contract "<keyword> file" phrases that imply a required deliverable container,
# mapped to the file extensions that satisfy them. Keyed on the lowercased word
# that appears immediately before "file" in the contract text.
_ARTIFACT_FORMAT_EXTENSIONS: dict[str, set[str]] = {
    "html": {"html", "htm"},
    "html5": {"html", "htm"},
    "htm": {"html", "htm"},
    "markdown": {"md", "markdown"},
    "json": {"json"},
    "yaml": {"yaml", "yml"},
    "css": {"css"},
    "pdf": {"pdf"},
    "csv": {"csv"},
}

# Explicit "<word> file" mentions, e.g. "single HTML file".
_KEYWORD_FILE_PATTERN = re.compile(r"\b([a-z0-9+#]{2,12})\s+file\b")
# Explicit ".ext" mentions, restricted to a curated allowlist so incidental
# tokens (e.g. "console.log", domain names) do not register as format demands.
_EXPLICIT_EXTENSION_PATTERN = re.compile(r"\.([a-z][a-z0-9]{0,4})\b")
_PROHIBITED_EXTENSION_CONTEXT_PATTERN = re.compile(
    r"\b(no|not|without|avoid|exclude|excluding|forbid|forbidden|prohibit|prohibited)\b"
    r"[\w\s,;:./-]{0,40}$"
)
# Verbs and prepositions that mark a named format as data the tool CONSUMES or
# EMITS at runtime, rather than as the deliverable artifact's own container.
# "convert a CSV file to JSON" names operands; "deliver a single HTML file"
# names the deliverable.
_OPERAND_FORMAT_CONTEXT_PATTERN = re.compile(
    r"\b(convert|converts|converting|convert(?:ed|er|ers)|pars(?:e|es|ing)|read|reads|reading"
    r"|load|loads|loading|import|imports|importing|accept|accepts|accepting|ingest|ingests"
    r"|transform|transforms|transforming|process|processes|processing|input|inputs"
    r"|given|valid|source|from|on)\b[\w\s,;:./'\"-]{0,40}$"
)
# The emitting half of the same idea, keyed on a command-line flag rather than a
# verb. A contract describing the tool's runtime output path introduces it with
# a flag — "flag -o/--output to specify output JSON file destination" — whereas a
# contract describing the deliverable never does.
#
# Keying on the word "output" itself was considered and rejected: "the output
# must be a single HTML file" is a genuine deliverable demand, so that signal
# would suppress real format requirements and re-open the incident this check
# exists for. "command-line" was rejected for the same reason ("a command-line
# tool delivered as a single HTML file"). A `--flag` token carries no such
# ambiguity.
_RUNTIME_OUTPUT_CONTEXT_PATTERN = re.compile(
    r"(?:--[a-z][a-z0-9-]*|\bstdout\b|\bstderr\b)[\w\s,;:./'\"-]{0,40}$"
)

_KNOWN_ARTIFACT_EXTENSIONS = {
    "html", "htm", "js", "mjs", "ts", "tsx", "jsx", "py", "rb", "go", "rs",
    "java", "cs", "cpp", "c", "css", "json", "md", "sh", "sql", "yaml", "yml",
    "pdf", "csv",
}


def mission_requires_equivalence(metadata: Any) -> bool:
    if not isinstance(metadata, dict):
        return False
    generated_output = metadata.get("generated_output")
    if not isinstance(generated_output, dict):
        return False
    if str(generated_output.get("source", "")).strip().lower() == "fallback":
        return False
    generated_code = str(generated_output.get("generated_code") or "").strip()
    return len(generated_code) >= 10


def build_equivalence_report(
    *,
    mission_id: str,
    requested_target_language: str | None,
    metadata: dict[str, Any],
    build_artifacts: list[dict[str, Any]],
    enforcement_enabled: bool,
) -> dict[str, Any]:
    generated_output = metadata.get("generated_output")
    generated_output = generated_output if isinstance(generated_output, dict) else {}
    feature_contract = _dict_value(metadata.get("feature_contract"))
    mission_contract = _dict_value(metadata.get("mission_contract"))
    aim = _dict_value(metadata.get("application_intelligence_map"))
    target_language = _target_language(
        requested_target_language=requested_target_language,
        mission_contract=mission_contract,
        generated_output=generated_output,
    )

    accepted_languages = _accepted_languages(
        requested_target_language=requested_target_language,
        mission_contract=mission_contract,
        target_language=target_language,
    )

    checks = [
        _check_generated_output_exists(generated_output),
        _check_generated_artifact(build_artifacts),
        _check_artifact_format(
            feature_contract,
            mission_contract,
            build_artifacts,
            generated_output,
            target_language,
        ),
        _check_language_alignment(generated_output, target_language, accepted_languages),
        _check_language_content_signature(generated_output, target_language),
        _check_acceptance_criteria(feature_contract, mission_contract, generated_output),
        _check_aim_consistency(aim, generated_output),
    ]
    # PORT missions — add concept coverage checks (advisory, not required)
    port_source_logicnodes = metadata.get("port_source_logicnodes")
    if isinstance(port_source_logicnodes, list) and port_source_logicnodes:
        port_generated_output = generated_output
        checks.extend(_port_concept_coverage_checks(port_source_logicnodes, port_generated_output))
    findings = [
        check["message"]
        for check in checks
        if check["status"] in {"fail", "manual_review"}
    ]
    required_failures = [
        check for check in checks if check["required"] and check["status"] == "fail"
    ]
    passed = not required_failures
    blocking = enforcement_enabled and bool(required_failures)
    status = "passed" if passed else ("blocked" if blocking else "review_required")

    return {
        "schema_version": EQUIVALENCE_REPORT_SCHEMA_VERSION,
        "report_id": f"equivalence-{mission_id}",
        "mission_id": mission_id,
        "generated_at": datetime.now(UTC).isoformat(),
        # Correctness scope: this report assesses whether the artifact matches the
        # contract (format, language, acceptance criteria), distinct from the
        # artifact's integrity block (digest/signature, verification_scope="integrity").
        "verification_scope": "correctness",
        "status": status,
        "passed": passed,
        "blocking": blocking,
        "enforcement_enabled": enforcement_enabled,
        "risk_level": _risk_level(checks=checks, blocking=blocking),
        "target_language": target_language,
        "accepted_languages": sorted(accepted_languages),
        "checks": checks,
        "findings": findings,
        "evidence_refs": _evidence_refs(metadata, build_artifacts),
        "source": "deterministic",
    }


def attach_behavioural_report(
    report: dict[str, Any],
    behavioural: dict[str, Any] | None,
    *,
    enforce: bool = False,
    require_evidence: bool = False,
) -> dict[str, Any]:
    """Attach a behavioural-equivalence section to a correctness *report*.

    The two scopes are kept as **separate sections rather than merged checks**
    (UPG-52). They answer different questions — "does the artifact match its
    contract" versus "does it behave correctly on real inputs" — and collapsing
    them would let a strong result in one silently compensate for a weak result
    in the other.

    Behavioural findings are surfaced in the top-level ``findings`` list so an
    operator sees them without knowing the section exists, but the correctness
    ``status``/``passed``/``blocking`` fields are **left untouched**: per UPG-53
    behavioural results are measured across real missions before they are
    allowed to gate anything.

    ``enforce`` (``MISSION_BEHAVIOURAL_ENFORCEMENT_ENABLED``, default off) is
    that switch. When on, a behavioural ``failed`` -- an executed vector that
    contradicted its expectation -- blocks. ``skipped`` never blocks unless
    ``require_evidence`` is explicitly True, while ``behavioural_evidence_state``
    distinguishes ``verified``, ``failed``, and ``unavailable``.
    """
    if not isinstance(behavioural, dict) or not behavioural:
        return report

    enriched = dict(report)
    enriched["behavioural"] = behavioural

    behavioural_findings = [
        f"[behavioural] {finding}"
        for finding in behavioural.get("findings", [])
        if isinstance(finding, str)
    ]
    if behavioural_findings:
        enriched["findings"] = [*report.get("findings", []), *behavioural_findings]
    b_status = str(behavioural.get("status") or "").strip().lower()
    if b_status == "passed":
        enriched["behavioural_evidence_state"] = "verified"
    elif b_status == "failed":
        enriched["behavioural_evidence_state"] = "failed"
    else:
        enriched["behavioural_evidence_state"] = "unavailable"
    enriched["behavioural_enforcement_enabled"] = enforce
    if b_status == "failed":
        # Never report overall PASS when an executed behavioural vector failed.
        enriched["passed"] = False
        enriched["risk_level"] = "high"
        if enforce:
            enriched["blocking"] = True
            enriched["status"] = "blocked"
            enriched["blocked_by"] = "behavioural"
        else:
            enriched["status"] = "failed"
    elif enforce and require_evidence and b_status != "passed":
        enriched["blocking"] = True
        enriched["passed"] = False
        enriched["status"] = "blocked"
        enriched["risk_level"] = "high"
        enriched["blocked_by"] = "behavioural_unavailable"
    return enriched


def attach_paired_port_equivalence(
    report: dict[str, Any],
    paired_result: dict[str, Any],
) -> dict[str, Any]:
    """Attach a Phase 6 paired-port equivalence result to ``equivalence_report.v1``."""
    updated = dict(report or {})
    updated["paired_port_equivalence"] = paired_result
    if not bool(paired_result.get("passed")):
        findings = list(updated.get("findings") or [])
        minimal = paired_result.get("minimal_failing_example")
        if isinstance(minimal, dict):
            findings.append(
                f"[paired_port] {minimal.get('fixture_id')}: {'; '.join(minimal.get('reasons') or [])}"
            )
        updated["findings"] = findings
        updated["passed"] = False
        updated["status"] = "failed"
    return updated


def _check_generated_output_exists(generated_output: dict[str, Any]) -> dict[str, Any]:
    code = str(generated_output.get("generated_code") or "").strip()
    if len(code) >= 10:
        return _check(
            check_id="generated_output_exists",
            title="Generated output exists",
            status="pass",
            required=True,
            message="Generated output has executable text.",
            evidence={"code_length_chars": len(code)},
        )
    return _check(
        check_id="generated_output_exists",
        title="Generated output exists",
        status="fail",
        required=True,
        message="Generated output is missing or too small to verify.",
        evidence={"code_length_chars": len(code)},
    )


def _check_generated_artifact(build_artifacts: list[dict[str, Any]]) -> dict[str, Any]:
    artifact = next(
        (
            item
            for item in build_artifacts
            if str(item.get("artifact_type", "")).lower() == GENERATED_OUTPUT_ARTIFACT_TYPE
        ),
        None,
    )
    if artifact is None:
        return _check(
            check_id="generated_artifact_verified",
            title="Generated artifact verified",
            status="fail",
            required=True,
            message="No generated-code build artifact is available.",
        )
    verification = artifact.get("verification") if isinstance(artifact, dict) else {}
    verification = verification if isinstance(verification, dict) else {}
    verified = bool(verification.get("verified"))
    digest = str(artifact.get("digest_sha256") or "").strip()
    if verified and digest:
        return _check(
            check_id="generated_artifact_verified",
            title="Generated artifact integrity verified",
            status="pass",
            required=True,
            message=(
                "Generated-code artifact passed integrity verification "
                "(digest/signature). This attests the bytes are intact, not that "
                "the artifact is correct — correctness is assessed by the other checks."
            ),
            evidence={
                "artifact_id": artifact.get("artifact_id"),
                "digest_sha256": digest,
                "verification_method": verification.get("verification_method"),
                "verification_scope": verification.get("verification_scope", "integrity"),
            },
        )
    return _check(
        check_id="generated_artifact_verified",
        title="Generated artifact verified",
        status="fail",
        required=True,
        message="Generated-code artifact is present but not verified.",
        evidence={
            "artifact_id": artifact.get("artifact_id"),
            "digest_sha256": digest,
            "verified": verified,
        },
    )


def _check_artifact_format(
    feature_contract: dict[str, Any],
    mission_contract: dict[str, Any],
    build_artifacts: list[dict[str, Any]],
    generated_output: dict[str, Any],
    target_language: str | None = None,
) -> dict[str, Any]:
    """Require the delivered artifact form to match an explicit contract format.

    The feature contract sometimes names a required deliverable container
    (e.g. "single self-contained HTML file"). Language equivalence is not
    enough: a JavaScript file does not satisfy a contract for an HTML file even
    though both are "javascript-adjacent". When the contract names a format and
    the packaged artifact's extension does not match, this is a required failure.
    When no explicit format is named, the check is advisory.
    """
    artifact = next(
        (
            item
            for item in build_artifacts
            if str(item.get("artifact_type", "")).lower() == GENERATED_OUTPUT_ARTIFACT_TYPE
        ),
        None,
    )
    manifest = artifact.get("manifest") if isinstance(artifact, dict) else {}
    manifest = manifest if isinstance(manifest, dict) else {}
    filename = str(
        manifest.get("filename") or generated_output.get("filename") or ""
    ).strip()
    actual_ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

    expected = _expected_artifact_extensions(
        _contract_format_text(feature_contract, mission_contract)
    )
    if not expected:
        return _check_declared_deliverables(
            feature_contract,
            generated_output,
            filename=filename,
            actual_ext=actual_ext,
        )
    if not actual_ext:
        return _check(
            check_id="artifact_format_matches_contract",
            title="Artifact format matches contract",
            status="fail",
            required=True,
            message="Artifact filename has no extension but the contract names a required format.",
            evidence={"expected_extensions": sorted(expected), "artifact_filename": filename},
        )
    if actual_ext in expected:
        return _check(
            check_id="artifact_format_matches_contract",
            title="Artifact format matches contract",
            status="pass",
            required=True,
            message="Delivered artifact format matches the contracted deliverable format.",
            evidence={
                "expected_extensions": sorted(expected),
                "artifact_extension": actual_ext,
                "artifact_filename": filename,
            },
        )
    # NOTE: an earlier attempt at this fix also downgraded any mismatch where
    # the artifact carried its target language's canonical extension (.py for
    # python, .js for javascript). That was too broad: it re-opened the very
    # incident this check exists for — a contract demanding "a single
    # self-contained HTML file" answered with `neon-pong.js` would have been
    # downgraded to advisory. Operand detection in
    # `_expected_artifact_extensions` is the correct and sufficient fix, because
    # it distinguishes formats the program *operates on* from the deliverable's
    # own container. A mismatch that survives that is real.
    return _check(
        check_id="artifact_format_matches_contract",
        title="Artifact format matches contract",
        status="fail",
        required=True,
        message=(
            f"Delivered artifact format '.{actual_ext}' does not match the "
            f"contracted deliverable format(s): {sorted(expected)}."
        ),
        evidence={
            "expected_extensions": sorted(expected),
            "artifact_extension": actual_ext,
            "artifact_filename": filename,
        },
    )


def _contract_deliverable_files(feature_contract: dict[str, Any]) -> list[str]:
    """Return filenames the feature contract named as deliverables.

    ``deliverables`` is normalised to ``[{"name": ..., "artifact_hint": ...}]``,
    so these are *structured* declarations rather than prose. That distinction
    matters: ``_is_filename_literal`` deliberately ignores ``index.html`` in
    narrative text because a dotted token there is almost always a usage
    example. A deliverables entry is the opposite — it is the contract stating
    what it expects to receive — so it is read separately from the prose scan.
    """
    raw = feature_contract.get("deliverables")
    if not isinstance(raw, list):
        return []
    names: list[str] = []
    for item in raw[:20]:
        if isinstance(item, dict):
            candidate = str(item.get("name") or item.get("artifact_hint") or "").strip()
        else:
            candidate = str(item or "").strip()
        if "." in candidate and len(candidate) <= 120:
            names.append(candidate)
    return names


def _check_declared_deliverables(
    feature_contract: dict[str, Any],
    generated_output: dict[str, Any],
    *,
    filename: str,
    actual_ext: str,
) -> dict[str, Any]:
    """Advisory comparison against the contract's declared deliverable list.

    Deliberately never a required failure. A contract naming four files that is
    satisfied by one self-contained file is frequently the *better* outcome —
    a single-file HTML game avoids the local-``file://`` CORS problem such
    contracts often flag themselves. The value here is visibility: reporting
    "no deliverable format was specified" when the contract named index.html,
    game.js, style.css and README.md hides a real gap behind a true-sounding
    statement.
    """
    declared = _contract_deliverable_files(feature_contract)
    delivered_files = generated_output.get("files")
    delivered_count = (
        len(delivered_files)
        if isinstance(delivered_files, list) and delivered_files
        else int(generated_output.get("file_count") or 0)
    )
    evidence: dict[str, Any] = {
        "artifact_filename": filename,
        "artifact_extension": actual_ext,
        "contract_deliverables": declared,
        "contract_deliverable_count": len(declared),
        "delivered_file_count": delivered_count,
    }
    if not declared:
        return _check(
            check_id="artifact_format_matches_contract",
            title="Artifact format matches contract",
            status="manual_review",
            required=False,
            message="No explicit deliverable format was specified in the contract.",
            evidence=evidence,
        )

    declared_exts = {
        name.rsplit(".", 1)[-1].lower() for name in declared if "." in name
    }
    evidence["contract_deliverable_extensions"] = sorted(declared_exts)
    shortfall = len(declared) > 1 and 0 < delivered_count < len(declared)

    if actual_ext and actual_ext in declared_exts:
        if shortfall:
            return _check(
                check_id="artifact_format_matches_contract",
                title="Artifact format matches contract",
                status="manual_review",
                required=False,
                message=(
                    f"Delivered {delivered_count} file(s) against {len(declared)} "
                    "contracted deliverables; the format matches but the "
                    "deliverable set needs review."
                ),
                evidence=evidence,
            )
        return _check(
            check_id="artifact_format_matches_contract",
            title="Artifact format matches contract",
            status="pass",
            required=False,
            message="Delivered artifact matches a contracted deliverable.",
            evidence=evidence,
        )
    return _check(
        check_id="artifact_format_matches_contract",
        title="Artifact format matches contract",
        status="manual_review",
        required=False,
        message=(
            "The contract named specific deliverables and the packaged artifact "
            "matches none of them."
        ),
        evidence=evidence,
    )


def _contract_format_text(
    feature_contract: dict[str, Any],
    mission_contract: dict[str, Any],
) -> str:
    parts: list[str] = []
    for contract in (feature_contract, mission_contract):
        if not isinstance(contract, dict):
            continue
        for key in ("summary", "title"):
            value = contract.get(key)
            if isinstance(value, str):
                parts.append(value)
        for key in ("functional_requirements", "acceptance_criteria", "deliverables"):
            parts.extend(_string_list(contract.get(key), limit=20))
    return " ".join(parts)


def _expected_artifact_extensions(contract_text: str) -> set[str]:
    text = contract_text.lower()
    expected: set[str] = set()
    for match in _KEYWORD_FILE_PATTERN.finditer(text):
        keyword = match.group(1)
        if keyword in _ARTIFACT_FORMAT_EXTENSIONS and not _is_operand_format_mention(
            text, match.start()
        ):
            expected |= _ARTIFACT_FORMAT_EXTENSIONS[keyword]
    for match in _EXPLICIT_EXTENSION_PATTERN.finditer(text):
        ext = match.group(1)
        if ext not in _KNOWN_ARTIFACT_EXTENSIONS:
            continue
        if _is_prohibited_extension_mention(text, match.start()):
            continue
        if _is_filename_literal(text, match.start()):
            continue
        expected.add(ext)
    return expected


def _is_filename_literal(text: str, extension_start: int) -> bool:
    """Return whether a ``.ext`` is part of a filename rather than a format demand.

    A dot immediately preceded by a word character belongs to a filename token —
    ``input.csv``, ``output.json``, ``report.md`` — which in contract text is
    almost always a **usage example**, not a statement about the deliverable's
    own format. A real format requirement reads ``"a single .html file"``, where
    the dot follows whitespace.

    This is the second half of the operand problem. The PM rewrites the contract
    during intake, and its acceptance criteria are written as CLI examples:

        Running `csv2json input.csv -o output.json` writes the JSON output...

    Those matched the explicit-extension pattern and made ``csv``/``json``
    required deliverable formats, so a correct ``csv2json.py`` was failed for not
    being a ``.csv`` — which then cascaded into a security-compliance block and
    stranded the mission at VERIFIED (observed live 2026-08-04, on the run
    immediately after the ``<format> file`` half of this was fixed).
    """
    return extension_start > 0 and (
        text[extension_start - 1].isalnum() or text[extension_start - 1] == "_"
    )


def _is_prohibited_extension_mention(text: str, extension_start: int) -> bool:
    context = text[max(0, extension_start - 48):extension_start]
    return bool(_PROHIBITED_EXTENSION_CONTEXT_PATTERN.search(context))


def _is_operand_format_mention(text: str, keyword_start: int) -> bool:
    """Return whether a "<format> file" mention is data the tool *processes*.

    The check was built for contracts that name the deliverable's own container
    ("deliver a single self-contained HTML file"). But a data-processing tool
    names formats it *operates on*: "convert a CSV file to JSON". Those are
    operands, not deliverables — the correct artifact for such a mission is a
    program, not a CSV.

    Treating them as required deliverable formats produced a live false
    positive: a Python CSV-to-JSON CLI delivered `csv2json.py` and was failed
    for "not matching the contracted deliverable format(s): ['csv', 'json']",
    which then cascaded into a hard security-compliance block (2026-08-04).

    Formats the tool *emits* at runtime are the same category and are detected
    the same way. The third live run of that mission still failed, on

        "Accept optional command-line flag -o/--output to specify output
         JSON file destination."

    in the contract's ``functional_requirements`` — a field the earlier fixes
    were never tested against, because they were validated against acceptance
    criteria alone while `_contract_format_text` reads five fields across two
    contracts.
    """
    context = text[max(0, keyword_start - 60):keyword_start]
    return bool(
        _OPERAND_FORMAT_CONTEXT_PATTERN.search(context)
        or _RUNTIME_OUTPUT_CONTEXT_PATTERN.search(context)
    )
