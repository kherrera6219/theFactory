"""Codegen, repair, security-audit, and visual-polish prompt builders."""

from __future__ import annotations

import json
from typing import Any

from ..hw_agent import build_hw_context_block
from .config import bind_prompt_asset_metadata
from .text import (
    _clean_text,
    _format_knowledge_context,
    _format_upstream_risks,
    _language_context,
    _safe_context_json,
)


def _wrap_untrusted(text: str, *, source: str, kind: str = "external_data") -> str:
    # Lazy import avoids tools_types -> llm_delegation -> prompts_codegen import cycle.
    from ..tools_types import wrap_untrusted_content

    return wrap_untrusted_content(text, source=source, kind=kind)


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _clean_lines(raw_items: Any, *, limit: int, max_length: int = 1000) -> str:
    items = raw_items[:limit] if isinstance(raw_items, list) else []
    return "\n".join(
        f"- {cleaned}" for item in items if (cleaned := _clean_text(item, max_length=max_length))
    )


def _format_deliverable_lines(raw_deliverables: Any) -> list[str]:
    if not isinstance(raw_deliverables, list):
        return []
    lines: list[str] = []
    for item in raw_deliverables[:12]:
        if isinstance(item, dict):
            d_name = _clean_text(item.get("name"), max_length=300)
            d_hint = _clean_text(item.get("artifact_hint"), max_length=300)
            if d_name:
                lines.append(f"- {d_name} ({d_hint})" if d_hint else f"- {d_name}")
        elif str(item or "").strip():
            lines.append(f"- {_clean_text(item, max_length=300)}")
    return lines


def _format_sow_sections(
    mission_contract: dict[str, Any],
    feature_contract: dict[str, Any],
    specialist_plan: dict[str, Any],
) -> str:
    sow_block = ""
    func_req_lines = _clean_lines(
        mission_contract.get("functional_requirements") or feature_contract.get("functional_requirements"),
        limit=16,
    )
    if func_req_lines:
        sow_block += f"Functional requirements (SOW):\n{func_req_lines}\n\n"
    non_func_lines = _clean_lines(
        mission_contract.get("non_functional_requirements") or feature_contract.get("non_functional_requirements"),
        limit=12,
    )
    if non_func_lines:
        sow_block += f"Non-functional requirements (SOW):\n{non_func_lines}\n\n"
    deliv_lines = _format_deliverable_lines(
        mission_contract.get("deliverables") or feature_contract.get("deliverables")
    )
    if deliv_lines:
        sow_block += f"Required deliverables (SOW):\n{chr(10).join(deliv_lines)}\n\n"
    oos_lines = _clean_lines(
        mission_contract.get("out_of_scope") or feature_contract.get("out_of_scope"),
        limit=10,
    )
    if oos_lines:
        sow_block += f"Out of scope (do not build):\n{oos_lines}\n\n"
    if specialist_plan:
        plan_summary = _clean_text(specialist_plan.get("plan_summary"), max_length=1000)
        plan_delivs = [
            d for item in (specialist_plan.get("deliverables") or [])[:10]
            if (d := _clean_text(item, max_length=300))
        ]
        if plan_summary or plan_delivs:
            sow_block += "Specialist Execution Plan:\n"
            if plan_summary:
                sow_block += f"- Summary: {plan_summary}\n"
            sow_block += "".join(f"- Step/Deliverable: {pd}\n" for pd in plan_delivs) + "\n"
    return sow_block


def _format_port_source_context(mission_context: dict[str, Any], target_language: str) -> str:
    port_nodes = mission_context.get("port_source_logicnodes") or []
    if not (port_nodes and isinstance(port_nodes, list)):
        return ""
    source_lang = _clean_text(str(mission_context.get("port_source_language") or "source"), max_length=32)
    node_lines = "\n".join(
        f"- {_clean_text(str(n.get('domain') or ''), max_length=32)}"
        f".{_clean_text(str(n.get('concept') or ''), max_length=48)}: "
        f"{_clean_text(str(n.get('intent') or ''), max_length=100)}"
        for n in port_nodes[:15] if isinstance(n, dict)
    )
    if not node_lines:
        return ""
    return (
        f"\nSource behavior extracted from original {source_lang} code:\n"
        f"{node_lines}\nPreserve this behavior in your {target_language} implementation.\n"
    )


def _format_repair_diagnosis(research_diag: Any) -> str:
    if not (isinstance(research_diag, dict) and research_diag):
        return ""
    diag_parts: list[str] = []
    if diag_summary := str(research_diag.get("diagnosis_summary") or ""):
        diag_parts.append(f"Summary: {diag_summary}")
    if roots := research_diag.get("root_causes") or []:
        diag_parts.append(
            "Identified Root Causes:\n"
            + "".join(f"  * {str(r)[:280]}\n" for r in roots[:8]).rstrip("\n")
        )
    if plan_steps := research_diag.get("repair_plan") or []:
        diag_parts.append(
            "Concrete Repair Plan:\n"
            + "".join(
                f"  * {step.get('file', '')}: {step.get('action', '')}\n"
                for step in plan_steps[:10] if isinstance(step, dict)
            ).rstrip("\n")
        )
    if not diag_parts:
        return ""
    wrapped_diag = _wrap_untrusted(
        "\n".join(diag_parts),
        source="repair_research_diagnosis",
        kind="sandbox_output",
    )
    return f"- QC Research Diagnosis:\n{wrapped_diag}\n"


def _format_repair_extra_meta(repair_ctx: dict[str, Any]) -> str:
    extra_meta = ""
    for key, label in (
        ("failing_files", "Failing files identified in traceback/findings"),
        ("related_files", "Related importing/imported files"),
        ("file_tree_manifest", "Project file tree manifest"),
    ):
        if vals := repair_ctx.get(key) or []:
            extra_meta += f"- {label}: {', '.join(str(f) for f in vals)}\n"
    if prev_errors := repair_ctx.get("previous_errors") or []:
        wrapped_errors = _wrap_untrusted(
            "; ".join(str(e)[:240] for e in prev_errors),
            source="repair_previous_errors",
            kind="sandbox_output",
        )
        extra_meta += f"- Prior attempt error summary:\n{wrapped_errors}\n"
    extra_meta += _format_repair_diagnosis(repair_ctx.get("research_diagnosis"))
    if operator_decisions := repair_ctx.get("operator_decisions"):
        cleaned = _clean_text(json.dumps(operator_decisions, ensure_ascii=True, default=str), max_length=2000)
        extra_meta += f"- Approved Operator Decisions (MUST honor): {cleaned}\n"
    if symbol_summary := str(repair_ctx.get("symbol_index_summary") or "")[:8000]:
        wrapped_symbols = _wrap_untrusted(
            symbol_summary,
            source="symbol_index_summary",
            kind="workspace_code",
        )
        extra_meta += (
            "- Cross-File Symbol Index (ensure exact matching exports & method names across slices):\n"
            f"{wrapped_symbols}\n"
        )
    return extra_meta


def _format_repair_block(repair_ctx: Any) -> tuple[str, list[Any]]:
    if not (isinstance(repair_ctx, dict) and repair_ctx):
        return "", []
    manifest = repair_ctx.get("file_tree_manifest")
    tree_manifest = manifest if isinstance(manifest, list) else []
    directives = str(repair_ctx.get("review_directives") or "")
    # Each directive is already wrapped as untrusted. Never cut them: a dropped one looks applied.
    directives_block = f"- Code review directives (address every one):\n{directives}\n" if directives else ""
    raw_command = str(repair_ctx.get("command") or "")
    wrapped_command = (
        _wrap_untrusted(raw_command, source="repair_command", kind="sandbox_output")
        if raw_command.strip()
        else ""
    )
    raw_stderr = str(repair_ctx.get("stderr_preview") or "")[:4000]
    raw_stdout = str(repair_ctx.get("stdout_preview") or "")[:6000]
    raw_prev_code = str(repair_ctx.get("previous_code") or "")[:260_000]
    wrapped_stderr = (
        _wrap_untrusted(raw_stderr, source="repair_stderr", kind="sandbox_output")
        if raw_stderr.strip()
        else ""
    )
    wrapped_stdout = (
        _wrap_untrusted(raw_stdout, source="repair_stdout", kind="sandbox_output")
        if raw_stdout.strip()
        else ""
    )
    wrapped_prev_code = (
        _wrap_untrusted(raw_prev_code, source="repair_previous_code", kind="generated_code")
        if raw_prev_code.strip()
        else ""
    )
    block = (
        f"\nRuntime QC Self-Repair Context (Attempt {repair_ctx.get('attempt', 1)}/{repair_ctx.get('max_attempts', 2)} — your "
        "previous generated code failed verification; fix every compiler, "
        "missing-export/method, test, and runtime failure across ALL affected files while "
        "preserving working functionality and untouched files. Every file you output must "
        "be complete from line 1 to end with zero placeholders or ellipses):\n"
        f"- Command:\n{wrapped_command}\n"
        f"- Exit code: {repair_ctx.get('exit_code')}\n"
        f"{_format_repair_extra_meta(repair_ctx)}"
        f"{directives_block}"
        f"- Stderr:\n{wrapped_stderr}\n"
        f"- Stdout:\n{wrapped_stdout}\n"
        f"- Previous code:\n{wrapped_prev_code}\n\n"
    )
    return block, tree_manifest


def _format_context_pack_blocks(
    mission_context: dict[str, Any], imported_source: str
) -> tuple[str, str]:
    stable_repo_block = ""
    imported_excerpt = ""
    context_pack = mission_context.get("context_pack")
    if isinstance(context_pack, dict) and (context_pack.get("target_files") or context_pack.get("aim_excerpt")):
        from ..context_pack import render_context_pack_for_prompt

        aim_excerpt = context_pack.get("aim_excerpt")
        if isinstance(aim_excerpt, dict) and aim_excerpt:
            stable_repo_block += f"\n{render_context_pack_for_prompt({'aim_excerpt': aim_excerpt})}\n"
            dynamic_pack = {k: v for k, v in context_pack.items() if k != "aim_excerpt"}
            if dynamic_pack.get("target_files") or dynamic_pack.get("slice") or dynamic_pack.get("neighbor_signatures"):
                imported_excerpt = "\n" + render_context_pack_for_prompt(dynamic_pack)
        else:
            imported_excerpt = "\n" + render_context_pack_for_prompt(context_pack)
    if imported_source.strip() and len(imported_source) <= 32_000:
        wrapped_repo = _wrap_untrusted(
            imported_source, source="imported_source", kind="brownfield_source"
        )
        stable_repo_block += (
            "\nImported project source (baseline repository — rewrite target files in place; "
            f"do not replace the tree with one invented file):\n{wrapped_repo}\n"
        )
    elif imported_source.strip() and not imported_excerpt:
        wrapped_repo = _wrap_untrusted(
            imported_source, source="imported_source", kind="brownfield_source"
        )
        imported_excerpt = (
            "\nImported project source (rewrite these files; do not replace the tree "
            f"with one invented file):\n{wrapped_repo}\n"
        )
    return stable_repo_block, imported_excerpt


_MAX_SLICE_WRITTEN_FILE_CHARS = 12_000


def _format_written_slice_file(path: Any, content: Any) -> str:
    text = str(content or "")
    if len(text) > _MAX_SLICE_WRITTEN_FILE_CHARS:
        text = (
            text[:_MAX_SLICE_WRITTEN_FILE_CHARS]
            + f"\n...[truncated from {len(text)} chars to {_MAX_SLICE_WRITTEN_FILE_CHARS}]"
        )
    return f"## FILE {_clean_text(str(path), max_length=160)}\n{text}"


def _format_active_slice_block(active_slice: Any, mission_context: dict[str, Any]) -> str:
    if not isinstance(active_slice, dict):
        return ""
    slice_files = [_clean_text(str(item), max_length=160) for item in (active_slice.get("files") or []) if str(item).strip()]
    if not slice_files:
        return ""
    written_block = ""
    if isinstance(written := mission_context.get("slice_files_already_written"), dict) and written:
        written_block = (
            "Files already written for this slice (stay consistent with them; do NOT output them again):\n"
            + "\n".join(_format_written_slice_file(p, c) for p, c in written.items())
            + "\n\n"
        )
    if isinstance(earlier := mission_context.get("files_from_earlier_slices"), dict) and earlier:
        written_block += (
            "Files written by earlier slices (use their exact names, globals, method names and DOM ids; do NOT output them again):\n"
            + "\n".join(f"## FILE {_clean_text(str(p), max_length=160)}\n{str(c)}" for p, c in earlier.items())
            + "\n\n"
        )
    slice_label = _clean_text(str(active_slice.get("title") or active_slice.get("id") or ""), max_length=200)
    return (
        f"THIS REPLY COVERS ONE SLICE OF A LARGER BUILD.\nSlice: {slice_label}\n"
        f"Write ONLY these files: {', '.join(slice_files)}.\n"
        "Other SOW deliverables are written in other replies; do not output them, but you may reference their names and interfaces.\n"
        f"{_clean_text(str(active_slice.get('description') or ''), max_length=1200)}\n{written_block}"
    )


_LANG_RUNTIME_RULES: dict[str, str] = {
    "typescript": (
        "For TypeScript, write standard ES modules using default imports (import process from "
        "'node:process', import fs from 'node:fs') — NEVER use CommonJS require() or "
        "require.main === module (which throws ReferenceError in ESM/Deno runtimes), and "
        "NEVER assign process.exitCode on an `import * as process` namespace (which throws "
        "TypeError: Cannot assign to property 'exitCode' of [object Module]); call "
        "process.exit(0) / process.exit(1) instead. Make any CLI entrypoint accept an "
        "optional input string or reader callback so tests never block on fs.readFileSync(0), "
        "guard CLI execution with ESM (e.g., comparing process.argv[1] against import.meta.url "
        'via fileURLToPath), and set "type": "module" if emitting package.json.\n'
    ),
    "zig": (
        "For Zig, target Zig 0.13.0 stdlib APIs (`std.mem.tokenizeAny`, "
        "`std.io.getStdIn().reader().readAllAlloc`, `std.io.getStdOut().writer()`). "
        "Ensure the primary `.zig` file compiles and runs directly with "
        "`zig run /workspace/<filename>` and imports any sibling helper `.zig` modules "
        'via relative `@import("...")` in the same directory.\n'
    ),
    "mathematica": (
        "For Mathematica, target Mathics3 (open-source Wolfram Language subset). For CLI "
        'scripts reading stdin, ALWAYS use `ReadList["/dev/stdin", String]` (NEVER '
        '`ReadString["stdin"]`, which Mathics3 leaves unevaluated, and NEVER '
        '`ReadList["stdin", ...]`, which fails with `Read::noopen`). Note that '
        '`ReadList["/dev/stdin", String]` returns `{}` on empty stdin (handle `{}` as 0) '
        'and joins lines as a list of strings. Use `WriteString["stdout", ...]` / '
        '`WriteString["stderr", ...]` or `Print[...]` and `Exit[0]` / `Exit[1]`. Prefer a '
        "self-contained `.wls` script (or load sibling `.wl` packages from "
        '`DirectoryName[$InputFileName]` with fallback `"/workspace"`) and stick to core '
        "Wolfram functions (`StringSplit`, `StringTrim`, `StringMatchQ`, `ToExpression`, "
        "`Total`) rather than Wolfram-only `Failure[...]`, `VerificationTest`, or "
        "`TestReport`.\n"
    ),
}


def _format_security_feedback_block(sqf: Any) -> str:
    if not (isinstance(sqf, dict) and sqf):
        return ""
    sf_lines = [
        "\nSecurity & Cryptography Bug Repair Pass (AGENT-05-SECURITY — SURGICAL DIFF ONLY):",
        "Fix every HIGH/CRITICAL security or cryptography defect below WITHOUT breaking existing functionality, exports, function signatures, DOM ids, or passing tests.",
        "Return ONLY the specific files you modify (each complete from line 1 to end) in the files array; do NOT rewrite untouched files.",
        f"- Security Verdict: {sqf.get('verdict')} ({sqf.get('high_critical_count', 0)} HIGH/CRITICAL)",
    ]
    if target_sec_files := sqf.get("target_files") or []:
        sf_lines.append("- Target files to patch: " + ", ".join(str(f) for f in target_sec_files[:10]))
    for finding in (sqf.get("findings") or [])[:8]:
        if isinstance(finding, dict):
            loc = f" in {finding.get('file')}" if finding.get("file") else ""
            sf_lines.append(
                f"- [{finding.get('severity', 'HIGH')}] {finding.get('rule', '')}{loc}: "
                f"{str(finding.get('message') or '')[:200]} -> FIX: {str(finding.get('remediation') or '')[:200]}"
            )
    if sqf.get("previous_code"):
        sf_lines.append(f"- Current code:\n{str(sqf['previous_code'])[:80000]}")
    return "\n".join(sf_lines) + "\n\n"


def _format_visual_feedback_block(vqf: Any) -> str:
    if not (isinstance(vqf, dict) and vqf):
        return ""
    vf_lines = [
        "\nVisual, UX Journey & Audio Polish Pass (AGENT-42-DESIGNER / AGENT-43-AUDIO — SURGICAL DIFF ONLY):",
        "Your code ALREADY passed functional tests. Upgrade ONLY visual polish, contrast, layout, user-journey UX, and audio/SFX/music WITHOUT altering core logic, exports, function signatures, DOM ids, or tests.",
        "Return ONLY the specific UI/CSS/audio files you modify (each complete from line 1 to end) in the files array; do NOT rewrite untouched core files.",
    ]
    if target_vis_files := vqf.get("target_files") or []:
        vf_lines.append("- Target files to patch: " + ", ".join(str(f) for f in target_vis_files[:10]))
    if vqf.get("visual_score") is not None:
        vf_lines.append(
            f"- Current scores: visual={vqf.get('visual_score')}/100, ux_journey={vqf.get('ux_journey_score')}/100, "
            f"modernity_grade={vqf.get('modernity_grade')}, audio_verdict={vqf.get('audio_verdict')}"
        )
    for key, label in (
        ("layout_defects", "Layout Defects"), ("journey_findings", "User Journey / UX Findings"),
        ("visual_upgrade_actions", "Required Visual Upgrades"), ("audio_findings", "Audio / SFX / Music Findings"),
    ):
        if isinstance(vals := vqf.get(key), list) and vals:
            vf_lines.append(f"- {label}: " + "; ".join(str(x)[:220] for x in vals[:6]))
    if vqf.get("previous_code"):
        vf_lines.append(f"- Current code:\n{str(vqf['previous_code'])[:80000]}")
    return "\n".join(vf_lines) + "\n\n"


def _select_tree_instruction(wants_tree: bool, slice_block: str, repair_block: str, tree_manifest: list[Any]) -> str:
    if repair_block and len(tree_manifest) > 1:
        return (
            "This is a repair. Return ONLY the files you change, each one complete, in the "
            "files array, and leave generated_code empty. Files you do not return are kept "
            "exactly as they are. Do not return the whole tree.\n"
        )
    if slice_block:
        return "Return the slice's files in the files array, each exactly once, and leave generated_code empty.\n"
    if wants_tree:
        return (
            "If the mission imported a project or the SOW lists multiple deliverable files, "
            "return a files array covering the tree you are delivering. Rewrite imported "
            "files in place. Put each file in the files array ONCE; leave generated_code "
            "empty when you use the files array (do not repeat the tree there).\n"
        )
    return "Generate a complete source file that satisfies the mission contract.\n"


def _build_codegen_prompt_parts(
    *,
    mission_context: dict[str, Any],
    mission_contract: dict[str, Any],
    logicnodes: list[dict[str, Any]],
    target_language: str,
    specialist_agent_id: str,
    recommended_provider: str,
    recommended_model: str,
) -> tuple[str, str]:
    """Return ``(stable_mission_prefix, dynamic_task_prompt)`` for prefix caching."""
    bind_prompt_asset_metadata("specialist_codegen.v1")
    feature_contract = _as_dict(mission_context.get("feature_contract"))
    specialist_plan = _as_dict(mission_context.get("specialist_plan"))
    contract_summary = _clean_text(
        mission_contract.get("contract_summary") or feature_contract.get("summary") or "Implement the mission",
        max_length=1200, preserve_newlines=True,
    )
    raw_acceptance = list(mission_contract.get("acceptance_criteria") or [])
    for item in feature_contract.get("acceptance_criteria") or []:
        if item not in raw_acceptance:
            raw_acceptance.append(item)
    acceptance = _clean_lines(raw_acceptance, limit=12) or "- Satisfy the mission contract."
    requirements = [
        f"- {_clean_text(item.get('domain'), max_length=64)}.{_clean_text(item.get('concept'), max_length=64)}: {_clean_text(item.get('intent'), max_length=500)}"
        for item in (mission_contract.get("logicnode_requirements") or [])[:16] if isinstance(item, dict)
    ]
    raw_sow_block = _format_sow_sections(mission_contract, feature_contract, specialist_plan)
    sow_context_block = (
        _wrap_untrusted(raw_sow_block.strip(), source="sow_contract", kind="sow_spec") + "\n\n"
        if raw_sow_block.strip()
        else ""
    )
    logicnode_lines = [
        _clean_text(json.dumps(node, sort_keys=True), max_length=220)
        for node in logicnodes[:12] if isinstance(node, dict)
    ]
    risk_context = _format_upstream_risks(mission_context)
    raw_knowledge_ctx = _format_knowledge_context(mission_context.get("knowledge_context"))
    knowledge_context = (
        _wrap_untrusted(raw_knowledge_ctx.strip(), source="knowledge_context", kind="knowledge_lake") + "\n\n"
        if raw_knowledge_ctx.strip()
        else ""
    )
    raw_pack_block = str(mission_context.get("knowledge_pack_block") or "").strip()
    knowledge_pack_block = (
        _wrap_untrusted(raw_pack_block, source="knowledge_pack", kind="knowledge_lake") + "\n\n"
        if raw_pack_block
        else ""
    )
    hw_context = build_hw_context_block(
        mission_type=str(mission_context.get("mission_type") or "BUILD_NEW"),
        language=target_language,
        logic_clusters=mission_context.get("logic_clusters") if isinstance(mission_context.get("logic_clusters"), dict) else None,
        prompt=str(mission_context.get("prompt") or mission_context.get("user_prompt") or ""),
        target_profile=str(mission_context.get("hw_target_profile")) if mission_context.get("hw_target_profile") else None,
    )
    port_source_context = _format_port_source_context(mission_context, target_language)
    imported_source = str(mission_context.get("imported_source_code") or mission_context.get("source_code") or "")
    context_pack = mission_context.get("context_pack")
    has_pack_files = isinstance(context_pack, dict) and bool(context_pack.get("target_files"))
    deliverables = mission_contract.get("deliverables") or feature_contract.get("deliverables")
    wants_tree = bool(imported_source.strip()) or has_pack_files or (isinstance(deliverables, list) and len(deliverables) > 1)
    repair_block, tree_manifest_for_repair = _format_repair_block(mission_context.get("runtime_qc_repair_context"))
    stable_repo_block, imported_excerpt = _format_context_pack_blocks(mission_context, imported_source)
    slice_block = _format_active_slice_block(mission_context.get("active_slice"), mission_context)
    tree_instruction = _select_tree_instruction(wants_tree, slice_block, repair_block, tree_manifest_for_repair)
    lang_runtime_rule = _LANG_RUNTIME_RULES.get(str(target_language or "").strip().lower(), "")

    from ..expanded_roles import format_expanded_briefs_for_prompt
    from ..experience_design import format_experience_briefs_for_prompt
    from ..security_engineering import format_security_spec_for_prompt
    from ..standards_research import format_standards_dossier_for_prompt

    raw_sd = mission_context.get("standards_dossier")
    standards_block = format_standards_dossier_for_prompt(raw_sd if isinstance(raw_sd, dict) else None)
    raw_sec = mission_context.get("security_architecture_spec")
    security_block = format_security_spec_for_prompt(raw_sec if isinstance(raw_sec, dict) else None)
    raw_vb = mission_context.get("visual_design_brief")
    raw_ab = mission_context.get("audio_design_brief")
    experience_block = format_experience_briefs_for_prompt(
        raw_vb if isinstance(raw_vb, dict) else None, raw_ab if isinstance(raw_ab, dict) else None
    )
    expanded_block = format_expanded_briefs_for_prompt(mission_context)
    security_feedback_block = _format_security_feedback_block(mission_context.get("security_qc_feedback"))
    visual_feedback_block = _format_visual_feedback_block(mission_context.get("visual_qc_feedback"))
    # Prompt-cache-optimized ordering: place ALL stable mission-wide sections
    # FIRST (sent inside systemInstruction for Gemini/Anthropic/OpenAI prefix
    # caching) and keep dynamic per-call context (slice assignment, repair errors,
    # QC feedback, runtime JSON) in the user prompt turn.
    stable_prefix = (
        f"You are {specialist_agent_id}, a {target_language} specialist.\n"
        f"Recommended model route: {recommended_provider}/{recommended_model}\n"
        "Return only JSON. No markdown, prose, or code fences.\n\n"
        f"Target language: {_clean_text(target_language, max_length=32)}\n"
        f"{_language_context(target_language)}"
        f"{lang_runtime_rule}"
        f"Mission: {contract_summary}\n"
        f"{sow_context_block}"
        f"Acceptance criteria:\n{acceptance}\n\n"
        f"Contract requirements:\n{chr(10).join(requirements) or '- primary_operation'}\n\n"
        f"{standards_block}"
        f"{security_block}"
        f"{experience_block}"
        f"{expanded_block}"
        f"{knowledge_context}"
        f"{knowledge_pack_block}"
        f"{risk_context}"
        f"{hw_context}"
        f"{port_source_context}"
        f"Extracted logicnode context:\n{chr(10).join(logicnode_lines) or '- none'}\n\n"
        f"{stable_repo_block}"
        "Required JSON keys:\n"
        "{\n"
        '  "generated_code": "complete source or ## FILE bundle",\n'
        '  "filename": "safe filename for the primary file",\n'
        '  "files": [{"path": "relative/path", "content": "file body"}],\n'
        '  "language": "target language",\n'
        '  "description": "one sentence",\n'
        '  "dependencies": ["package names"],\n'
        '  "usage_example": "one short usage example"\n'
        "}"
    )
    dynamic_prompt = (
        f"{tree_instruction}"
        f"{slice_block}"
        f"{imported_excerpt}"
        f"{repair_block}"
        f"{security_feedback_block}"
        f"{visual_feedback_block}"
        f"Safe mission context: {_safe_context_json(mission_context)}"
    )
    return stable_prefix, dynamic_prompt


def _build_codegen_prompt(
    *,
    mission_context: dict[str, Any],
    mission_contract: dict[str, Any],
    logicnodes: list[dict[str, Any]],
    target_language: str,
    specialist_agent_id: str,
    recommended_provider: str,
    recommended_model: str,
) -> str:
    """Backward-compatible single-string wrapper around ``_build_codegen_prompt_parts``."""
    stable_prefix, dynamic_prompt = _build_codegen_prompt_parts(
        mission_context=mission_context,
        mission_contract=mission_contract,
        logicnodes=logicnodes,
        target_language=target_language,
        specialist_agent_id=specialist_agent_id,
        recommended_provider=recommended_provider,
        recommended_model=recommended_model,
    )
    return f"{stable_prefix}\n\n{dynamic_prompt}"
