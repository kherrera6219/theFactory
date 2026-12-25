"""Helper checks and metadata utilities for deterministic equivalence verification.

Extracted from :mod:`orchestrator.equivalence_verifier`.
"""

from __future__ import annotations

import re
from typing import Any

# Filler words excluded when reducing an acceptance criterion to salient terms.
_CRITERION_STOPWORDS = {
    "that", "this", "with", "from", "into", "when", "then", "must", "should",
    "will", "shall", "without", "successfully", "directly", "allows", "using",
    "their", "there", "which", "while", "after", "before", "between", "single",
    "able", "they", "them", "have", "been", "such", "than", "each", "also",
}

# Target languages Python is least likely to be confused with, and where an LLM
# specialist falling back to a Python simulation is both plausible (weaker
# LLM codegen support) and cheap to detect confidently (little syntactic
# overlap with Python). Deliberately not all 19 supported languages — see
# _check_language_content_signature's docstring.
_PYTHON_DISSIMILAR_LANGUAGES = {"c", "cpp", "c++", "r", "go", "golang", "rust", "shell", "bash", "sh"}

# Unambiguous Python syntax tells. Each pattern alone can incidentally appear
# in another language's comments/strings, so the check requires multiple
# independent matches (see _PYTHON_SIGNAL_MIN_MATCHES) rather than trusting any
# single one. The "def" pattern tolerates an optional `-> ReturnType` before the
# colon (real-world Python fallback artifacts are typically type-hinted).
_PYTHON_SIGNAL_PATTERNS: list[re.Pattern[str]] = [
    re.compile(r"\bdef\s+\w+\s*\([^)]*\)\s*(->\s*[^:\n]+)?:"),
    re.compile(r"^\s*elif\b", re.MULTILINE),
    re.compile(r"^\s*(from\s+[\w.]+\s+)?import\s+[\w.]+(\s*,\s*[\w.]+)*\s*$", re.MULTILINE),
    re.compile(r"\bself\b"),
]
_PYTHON_SIGNAL_MIN_MATCHES = 2


def _check_language_alignment(
    generated_output: dict[str, Any],
    target_language: str | None,
    accepted_languages: set[str] | None = None,
) -> dict[str, Any]:
    """Require the generated language to be one the contract actually accepts.

    The mission has two representations of "what language": the scalar
    ``requested_target_language`` captured at intake, and the
    ``target_languages`` list the CEO widens during contract generation (a
    browser game requested as "javascript" legitimately ships as
    ``["javascript", "html", "css"]``).  Comparing only against the intake
    scalar fails deliverables the contract explicitly permits, so the accepted
    set — not the single target — decides this check.
    """
    generated_language = str(generated_output.get("language") or "").strip().lower()
    target = str(target_language or "").strip().lower()
    accepted = {item for item in (accepted_languages or set()) if item}
    if target:
        accepted.add(target)
    evidence = {
        "generated_language": generated_language,
        "target_language": target,
        "accepted_languages": sorted(accepted),
    }
    if not generated_language or not accepted:
        return _check(
            check_id="language_alignment",
            title="Language alignment",
            status="manual_review",
            required=False,
            message="Language metadata is incomplete and needs review.",
            evidence=evidence,
        )
    if generated_language == target:
        return _check(
            check_id="language_alignment",
            title="Language alignment",
            status="pass",
            required=True,
            message="Generated output language matches the target language.",
            evidence=evidence,
        )
    if generated_language in accepted:
        return _check(
            check_id="language_alignment",
            title="Language alignment",
            status="pass",
            required=True,
            message=(
                "Generated output language is one of the contract's accepted "
                "target languages."
            ),
            evidence=evidence,
        )
    return _check(
        check_id="language_alignment",
        title="Language alignment",
        status="fail",
        required=True,
        message="Generated output language is not an accepted contract language.",
        evidence=evidence,
    )


def _check_language_content_signature(
    generated_output: dict[str, Any],
    target_language: str | None,
) -> dict[str, Any]:
    """Detect a Python-fallback substitution that self-reported the right language.

    ``_check_language_alignment`` compares ``generated_output["language"]``
    against the target language, but both values are ultimately supplied by the
    same LLM call that produced ``generated_code`` — a specialist that
    internally falls back to writing Python can still label its own output with
    the requested language, and that comparison can never catch it. Confirmed
    against the 2026-06-30 20-mission battery: the C and R missions both
    silently delivered working Python (a ``ctypes``-based C-source generator, a
    Python function simulating R's vectorization rules) labeled as their
    requested language.

    This check instead inspects ``generated_code`` text directly, but only for
    languages Python is least likely to be confused with (see
    ``_PYTHON_DISSIMILAR_LANGUAGES``) — deliberately not all 19 supported
    languages. A hand-rolled marker table degrades fast as more languages with
    syntactic overlap are added (JS/TS/Java/C#/C++ all share braces and
    semicolons); for any language not in scope, this returns ``manual_review``
    ("not evaluated"), never ``fail`` ("assumed wrong").
    """
    target = str(target_language or "").strip().lower()
    if target not in _PYTHON_DISSIMILAR_LANGUAGES:
        return _check(
            check_id="language_content_signature",
            title="Language content signature",
            status="manual_review",
            required=False,
            message=(
                "Content-based language verification is not implemented for "
                f"'{target or 'unknown'}'; relying on self-reported language metadata."
            ),
            evidence={"target_language": target},
        )

    code = str(generated_output.get("generated_code") or "")
    if not code.strip():
        return _check(
            check_id="language_content_signature",
            title="Language content signature",
            status="manual_review",
            required=False,
            message="No generated code available to inspect for a language signature.",
            evidence={"target_language": target},
        )

    code_to_inspect = code
    if "## FILE " in code:
        from .file_tree import parse_file_tree  # noqa: PLC0415

        parsed_files = parse_file_tree(code)
        if len(parsed_files) > 1:
            ignored_doc_names = {"LICENSE", "MIGRATION_NOTES.md"}
            ignored_exts = (".md", ".yaml", ".yml", ".json", ".txt")
            non_py_sources = [
                item["content"]
                for item in parsed_files
                if not item["path"].endswith(".py")
                and item["path"].split("/")[-1] not in ignored_doc_names
                and not item["path"].endswith(ignored_exts)
            ]
            if non_py_sources:
                code_to_inspect = "\n\n".join(non_py_sources)

    python_matches = sum(1 for pattern in _PYTHON_SIGNAL_PATTERNS if pattern.search(code_to_inspect))

    if python_matches >= _PYTHON_SIGNAL_MIN_MATCHES:
        return _check(
            check_id="language_content_signature",
            title="Language content signature",
            status="fail",
            required=True,
            message=(
                f"Generated code contains unambiguous Python syntax (matched "
                f"{python_matches} independent tells) but the target language is "
                f"'{target}' — this looks like a Python simulation rather than real "
                f"{target} source."
            ),
            evidence={"target_language": target, "python_signals_matched": python_matches},
        )
    return _check(
        check_id="language_content_signature",
        title="Language content signature",
        status="pass",
        required=True,
        message=f"No contradicting Python syntax signature found for target language '{target}'.",
        evidence={"target_language": target, "python_signals_matched": python_matches},
    )


def _check_acceptance_criteria(
    feature_contract: dict[str, Any],
    mission_contract: dict[str, Any],
    generated_output: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate each acceptance criterion against the generated output.

    Previously this check always returned ``manual_review`` without inspecting
    the artifact — acceptance criteria were never actually verified. It now
    reduces each criterion to salient terms and reports per-criterion coverage
    against the generated code and description. The check stays advisory
    (``required=False``) because keyword coverage is a heuristic signal, not a
    proof, but it surfaces *which* criteria are unaddressed rather than deferring
    all of them wholesale.
    """
    criteria = _string_list(feature_contract.get("acceptance_criteria"), limit=10)
    if not criteria:
        criteria = _string_list(mission_contract.get("acceptance_criteria"), limit=10)
    if not criteria:
        return _check(
            check_id="acceptance_criteria_mapped",
            title="Acceptance criteria mapped",
            status="manual_review",
            required=False,
            message="No explicit acceptance criteria were available for equivalence verification.",
        )

    search_text = (
        str(generated_output.get("description") or "")
        + " "
        + str(generated_output.get("generated_code") or "")
    ).lower()

    criteria_status: list[dict[str, Any]] = []
    for criterion in criteria:
        keywords = _criterion_keywords(criterion)
        covered = [keyword for keyword in keywords if keyword in search_text]
        ratio = round(len(covered) / len(keywords), 3) if keywords else 0.0
        criteria_status.append(
            {
                "criterion": criterion,
                "covered_ratio": ratio,
                "status": "covered" if ratio >= 0.5 else "needs_review",
            }
        )

    needs_review = [item for item in criteria_status if item["status"] == "needs_review"]
    if needs_review:
        return _check(
            check_id="acceptance_criteria_mapped",
            title="Acceptance criteria mapped",
            status="manual_review",
            required=False,
            message=(
                f"{len(needs_review)} of {len(criteria)} acceptance criteria are not "
                "clearly reflected in the generated output and need manual review."
            ),
            evidence={"criteria_status": criteria_status, "criteria_count": len(criteria)},
        )
    return _check(
        check_id="acceptance_criteria_mapped",
        title="Acceptance criteria mapped",
        status="pass",
        required=False,
        message="All acceptance criteria are heuristically reflected in the generated output.",
        evidence={"criteria_status": criteria_status, "criteria_count": len(criteria)},
    )


def _criterion_keywords(criterion: str) -> list[str]:
    """Reduce an acceptance criterion to salient lowercased terms for matching."""
    tokens = re.split(r"[^a-z0-9]+", criterion.lower())
    seen: list[str] = []
    for token in tokens:
        if len(token) < 4 or token in _CRITERION_STOPWORDS:
            continue
        if token not in seen:
            seen.append(token)
    return seen


def _check_aim_consistency(
    aim: dict[str, Any],
    generated_output: dict[str, Any],
) -> dict[str, Any]:
    if not aim:
        return _check(
            check_id="aim_context_available",
            title="AIM context available",
            status="manual_review",
            required=False,
            message="No AIM was available for source-context comparison.",
        )
    detected_languages = {
        str(item).strip().lower()
        for item in aim.get("detected_languages", [])
        if str(item).strip()
    }
    generated_language = str(generated_output.get("language") or "").strip().lower()
    if generated_language and generated_language in detected_languages:
        status = "pass"
        message = "Generated output language is represented in the AIM language inventory."
    else:
        status = "manual_review"
        message = "AIM is available, but language equivalence needs review."
    return _check(
        check_id="aim_context_available",
        title="AIM context available",
        status=status,
        required=False,
        message=message,
        evidence={
            "aim_id": aim.get("aim_id"),
            "detected_languages": sorted(detected_languages),
            "generated_language": generated_language,
        },
    )


def _check(
    *,
    check_id: str,
    title: str,
    status: str,
    required: bool,
    message: str,
    evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "check_id": check_id,
        "title": title,
        "status": status,
        "required": required,
        "message": message,
        "evidence": evidence or {},
    }


def _target_language(
    *,
    requested_target_language: str | None,
    mission_contract: dict[str, Any],
    generated_output: dict[str, Any],
) -> str | None:
    generated_language = str(generated_output.get("language") or "").strip().lower()
    if generated_language:
        return str(requested_target_language or generated_language).strip().lower()
    target_languages = mission_contract.get("target_languages")
    if isinstance(target_languages, list):
        for item in target_languages:
            candidate = str(item or "").strip().lower()
            if candidate:
                return candidate
    candidate = str(requested_target_language or "").strip().lower()
    return candidate or None


def _accepted_languages(
    *,
    requested_target_language: str | None,
    mission_contract: dict[str, Any],
    target_language: str | None,
) -> set[str]:
    """Every language the mission legitimately permits the artifact to be in.

    ``_target_language`` deliberately returns a single headline language for
    reporting.  Enforcement needs the full set: the intake request, the
    resolved target, and every entry of ``mission_contract["target_languages"]``
    — the list the CEO produces when a deliverable spans more than one
    language.
    """
    accepted: set[str] = set()
    for value in (requested_target_language, target_language):
        candidate = str(value or "").strip().lower()
        if candidate:
            accepted.add(candidate)
    target_languages = mission_contract.get("target_languages")
    if isinstance(target_languages, list):
        for item in target_languages:
            candidate = str(item or "").strip().lower()
            if candidate:
                accepted.add(candidate)
    return accepted


def _evidence_refs(
    metadata: dict[str, Any],
    build_artifacts: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    if isinstance(metadata.get("feature_contract"), dict):
        refs.append({"type": "metadata", "ref": "feature_contract"})
    if isinstance(metadata.get("mission_contract"), dict):
        refs.append({"type": "metadata", "ref": "mission_contract"})
    if isinstance(metadata.get("application_intelligence_map"), dict):
        refs.append({"type": "metadata", "ref": "application_intelligence_map"})
    for artifact in build_artifacts[:10]:
        refs.append(
            {
                "type": "build_artifact",
                "ref": artifact.get("artifact_id"),
                "artifact_type": artifact.get("artifact_type"),
                "digest_sha256": artifact.get("digest_sha256"),
            }
        )
    return refs


def _risk_level(*, checks: list[dict[str, Any]], blocking: bool) -> str:
    if blocking:
        return "high"
    if any(check["status"] == "fail" for check in checks):
        return "medium"
    if any(check["status"] == "manual_review" for check in checks):
        return "medium"
    return "low"


def _port_concept_coverage_checks(
    source_logicnodes: list[dict[str, Any]],
    generated_output: dict[str, Any],
) -> list[dict[str, Any]]:
    """Advisory concept coverage checks for PORT missions.

    Verifies that domain.concept pairs from the source extraction are
    reflected in the generated output description. All checks are
    required=False — semantic equivalence is advisory for PORT.
    """
    source_concepts = {
        f"{str(n.get('domain') or '').strip()}.{str(n.get('concept') or '').strip()}"
        for n in source_logicnodes
        if isinstance(n, dict) and n.get("concept")
    }
    if not source_concepts:
        return []

    description = str(generated_output.get("description") or "").lower()
    generated_code = str(generated_output.get("generated_code") or "").lower()
    search_text = description + " " + generated_code

    checks = []
    for concept_key in sorted(source_concepts)[:20]:
        parts = concept_key.split(".", 1)
        concept_name = parts[1] if len(parts) > 1 else concept_key
        concept_slug = concept_name.replace("_", " ").replace("-", " ").lower()
        present = concept_slug in search_text or concept_name.lower() in search_text
        checks.append({
            "check": f"port_concept_preserved:{concept_key}",
            "status": "pass" if present else "manual_review",
            "required": False,
            "message": (
                f"Source concept '{concept_key}' found in generated output."
                if present
                else (
                    f"Source concept '{concept_key}' not detected"
                    " in generated output — manual review."
                )
            ),
        })
    return checks


def _dict_value(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _string_list(value: Any, *, limit: int) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip()[:220] for item in value if str(item).strip()][:limit]
