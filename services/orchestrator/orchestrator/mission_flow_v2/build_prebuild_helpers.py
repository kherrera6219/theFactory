"""Pre-build support dossiers, design briefs, Pod E discovery, and expanded-role activation."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from ..mission_flow import append_chain_event
from .base import _setting_bool
from .build_planning_helpers import _extract_expanded_source_inputs

LOGGER = logging.getLogger(__name__)


def _pb() -> Any:
    """Resolve the live ``phases_build`` module so test monkeypatches apply."""
    from . import phases_build as mod

    return mod


async def _ensure_expanded_roles_and_pod_e(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    target_language: str,
) -> dict[str, Any]:
    """Deterministically plan expanded roles (44..70) and run read-only Pod E analysis."""
    from ..expanded_roles import (
        plan_expanded_role_activations,
        run_pod_e_legacy_analysis,
    )

    pb = _pb()
    exp_fc = (
        metadata.get("feature_contract")
        if isinstance(metadata.get("feature_contract"), dict)
        else None
    )
    exp_mc = (
        metadata.get("mission_contract")
        if isinstance(metadata.get("mission_contract"), dict)
        else None
    )
    exp_prompt = str(getattr(mission, "prompt", "") or "")
    exp_mtype = str(metadata.get("mission_type") or "BUILD_NEW")
    exp_tier = str(metadata.get("build_tier") or "full_v1")
    exp_complexity = str((exp_fc or {}).get("estimated_complexity") or metadata.get("complexity") or "medium")
    exp_source, exp_file_paths = _extract_expanded_source_inputs(metadata)
    existing_plan = metadata.get("expanded_role_plan")
    if isinstance(existing_plan, dict) and existing_plan.get("schema_version") == "expanded_role_plan.v1":
        role_plan = existing_plan
    else:
        role_plan = plan_expanded_role_activations(
            prompt=exp_prompt,
            mission_type=exp_mtype,
            build_tier=exp_tier,
            complexity=exp_complexity,
            feature_contract=exp_fc,
            mission_contract=exp_mc,
            source_code=exp_source,
            file_paths=exp_file_paths,
            expanded_roster_enabled=_setting_bool(settings, "expanded_roster_enabled", True),
            pod_e_enabled=_setting_bool(settings, "pod_e_legacy_analysis_enabled", True),
        )
        metadata["expanded_role_plan"] = role_plan
        if role_plan.get("selected_roles"):
            append_chain_event(
                metadata,
                event_type="MISSION_EXPANDED_ROLES_PLANNED",
                agent_id="AGENT-02-CEO",
                details={
                    "selected_count": len(role_plan["selected_roles"]),
                    "selected_roles": role_plan["selected_roles"][:15],
                    "pod_e_dialects": role_plan.get("pod_e_dialects") or [],
                },
            )
    if role_plan.get("pod_e_dialects") and not isinstance(metadata.get("pod_e_analysis"), dict):
        pod_e_report = run_pod_e_legacy_analysis(
            mission_id=mission_id,
            dialects=list(role_plan["pod_e_dialects"]),
            source_code=exp_source,
            file_paths=exp_file_paths,
        )
        metadata["pod_e_analysis"] = pod_e_report
        append_chain_event(
            metadata,
            event_type="MISSION_POD_E_LEGACY_ANALYZED",
            agent_id="AGENT-61-PODE-MGR",
            details={
                "dialects": pod_e_report.get("dialects") or [],
                "unsupported_count": len(pod_e_report.get("unsupported_constructs") or []),
                "original_executed": False,
            },
        )
        try:
            from ..audit_events import record_support_agent_action as record_exp_action

            await record_exp_action(
                app,
                mission_id=mission_id,
                mission=mission,
                agent_id="AGENT-61-PODE-MGR",
                event_type="MISSION_POD_E_LEGACY_ANALYZED",
                payload_summary={
                    "dialects": pod_e_report.get("dialects") or [],
                    "unsupported_count": len(pod_e_report.get("unsupported_constructs") or []),
                    "original_executed": False,
                },
            )
            await record_exp_action(
                app,
                mission_id=mission_id,
                mission=mission,
                agent_id="AGENT-62-PODE-AUDIT",
                event_type="MISSION_POD_E_TRACEABILITY_AUDIT",
                status="WARNING" if pod_e_report.get("unsupported_constructs") else "SUCCESS",
                payload_summary={
                    "dialects": pod_e_report.get("dialects") or [],
                    "traceability_status": (pod_e_report.get("traceability_audit") or {}).get("status"),
                },
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("Pod E audit ledger write skipped for %s: %s", mission_id, type(exc).__name__)
        try:
            from ..protocol_bus_producer import send_delta_audit
            from .build_planning_helpers import _map_verdict_to_audit_result

            pe_trace = pod_e_report.get("traceability_audit") or {}
            pe_status = str(pe_trace.get("status") or "PASS").lower()
            await asyncio.to_thread(
                send_delta_audit,
                settings=settings,
                sender="AGENT-62-PODE-AUDIT",
                recipient="broadcast",
                audit_result=_map_verdict_to_audit_result(pe_status),
                verification_method="pod_e_traceability",
                tolerance_score=1.0 if pe_status == "pass" else 0.7,
                findings={
                    "mission_id": mission_id,
                    "dialects": pod_e_report.get("dialects") or [],
                    "unsupported_count": len(pod_e_report.get("unsupported_constructs") or []),
                    "original_executed": False,
                },
                correlation_id=f"delta-{mission_id}-pod-e-traceability",
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("Delta Pod E dispatch skipped for %s: %s", mission_id, type(exc).__name__)
        try:
            pe_dialects = ", ".join(pod_e_report.get("dialects") or [])
            pe_unsup = ", ".join(str(u) for u in (pod_e_report.get("unsupported_constructs") or [])[:6])
            await asyncio.to_thread(
                pb.knowledge_lake.index_mission_lesson,
                settings=settings,
                mission_id=mission_id,
                category="legacy_discovery",
                topic="-".join(pod_e_report.get("dialects") or [])[:48] or "pod-e",
                language=target_language,
                summary=f"Pod E legacy discovery ({pe_dialects}): {pe_unsup or 'clean inventory'}",
                details={
                    "dialects": pod_e_report.get("dialects") or [],
                    "original_executed": False,
                },
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("Knowledge Lake Pod E write skipped for %s: %s", mission_id, type(exc).__name__)
    return role_plan


async def _ensure_hw_profile_dossier(
    *,
    app: Any,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    pre_target_lang: str,
    mtype: str,
    prompt_text: str,
    record_support_agent_action: Any,
) -> None:
    from ..hw_agent import resolve_hw_target_profile

    if isinstance(metadata.get("hw_target_profile"), dict):
        return
    raw_clusters = metadata.get("logic_clusters")
    hw_profile = resolve_hw_target_profile(
        language=pre_target_lang,
        mission_type=mtype,
        prompt=prompt_text,
        logic_clusters=raw_clusters if isinstance(raw_clusters, dict) else None,
    )
    metadata["hw_target_profile"] = hw_profile
    append_chain_event(
        metadata,
        event_type="MISSION_HW_PROFILE_APPLIED",
        agent_id="AGENT-09-HW",
        details={
            "profile_id": hw_profile.get("profile_id"),
            "label": hw_profile.get("label"),
        },
    )
    await record_support_agent_action(
        app,
        mission_id=mission_id,
        mission=mission,
        agent_id="AGENT-09-HW",
        event_type="MISSION_HW_PROFILE_APPLIED",
        payload_summary={
            "profile_id": hw_profile.get("profile_id"),
            "label": hw_profile.get("label"),
        },
    )


async def _ensure_standards_dossier(
    *,
    app: Any,
    settings: Any,
    pb: Any,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    prompt_text: str,
    pre_target_lang: str,
    build_tier: str,
    mtype: str,
    fc: dict[str, Any] | None,
    mc: dict[str, Any] | None,
    record_support_agent_action: Any,
) -> None:
    from ..standards_research import detect_standards_scope, generate_standards_dossier

    std_scope = detect_standards_scope(
        prompt=prompt_text,
        target_language=pre_target_lang,
        build_tier=build_tier,
        mission_type=mtype,
        feature_contract=fc,
        mission_contract=mc,
    )
    metadata["standards_scope"] = std_scope
    if not (
        std_scope.get("needs_standards_research")
        and _setting_bool(settings, "standards_research_enabled", True)
        and not isinstance(metadata.get("standards_dossier"), dict)
    ):
        return
    dossier = await generate_standards_dossier(
        mission_id=mission_id,
        prompt=prompt_text,
        target_language=pre_target_lang,
        build_tier=build_tier,
        mission_type=mtype,
        feature_contract=fc,
        mission_contract=mc,
        scope=std_scope,
        settings=settings,
    )
    metadata["standards_dossier"] = dossier
    append_chain_event(
        metadata,
        event_type="MISSION_STANDARDS_RESEARCHED",
        agent_id="AGENT-06-IS",
        details={
            "build_tier": build_tier,
            "source": dossier.get("source"),
            "domains": dossier.get("domains") or [],
            "standard_count": len(dossier.get("standards") or []),
        },
    )
    await record_support_agent_action(
        app,
        mission_id=mission_id,
        mission=mission,
        agent_id="AGENT-06-IS",
        event_type="MISSION_STANDARDS_RESEARCHED",
        payload_summary={
            "build_tier": build_tier,
            "source": dossier.get("source"),
            "standard_count": len(dossier.get("standards") or []),
        },
    )
    try:
        from ..protocol_bus_producer import send_sigma_knowledge

        await asyncio.to_thread(
            send_sigma_knowledge,
            settings=settings,
            sender="AGENT-06-IS",
            recipient="broadcast",
            knowledge_type="standards_dossier",
            embedding_ref=f"standards:{mission_id}",
            relevance_scope=pre_target_lang,
            content={
                "mission_id": mission_id,
                "build_tier": build_tier,
                "domains": dossier.get("domains") or [],
                "standard_count": len(dossier.get("standards") or []),
            },
            correlation_id=f"sigma-{mission_id}-standards",
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("Sigma standards dispatch skipped for %s: %s", mission_id, type(exc).__name__)
    try:
        std_names = ", ".join(
            str(s.get("name") or s.get("id") or "")
            for s in (dossier.get("standards") or [])[:8]
            if isinstance(s, dict)
        )
        await asyncio.to_thread(
            pb.knowledge_lake.index_mission_lesson,
            settings=settings,
            mission_id=mission_id,
            category="standards",
            topic="-".join(str(d) for d in (dossier.get("domains") or [])[:3]) or "dossier",
            language=pre_target_lang,
            summary=f"Standards dossier ({build_tier}): {std_names}".strip(),
            details={"domains": dossier.get("domains") or [], "build_tier": build_tier},
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug(
            "Knowledge Lake standards lesson write skipped for %s: %s",
            mission_id,
            type(exc).__name__,
        )


async def _record_security_spec_ready(
    *,
    app: Any,
    settings: Any,
    pb: Any,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    res: dict[str, Any],
    build_tier: str,
    sec_scope: dict[str, Any],
    pre_target_lang: str,
    record_support_agent_action: Any,
) -> None:
    metadata["security_architecture_spec"] = res
    needs_crypto = bool(sec_scope.get("needs_crypto_controls"))
    append_chain_event(
        metadata,
        event_type="MISSION_SECURITY_SPEC_READY",
        agent_id="AGENT-05-SECURITY",
        details={
            "build_tier": build_tier,
            "source": res.get("source"),
            "needs_crypto_controls": needs_crypto,
        },
    )
    await record_support_agent_action(
        app,
        mission_id=mission_id,
        mission=mission,
        agent_id="AGENT-05-SECURITY",
        event_type="MISSION_SECURITY_SPEC_READY",
        payload_summary={
            "build_tier": build_tier,
            "source": res.get("source"),
            "needs_crypto_controls": needs_crypto,
        },
    )
    try:
        sec_controls = ", ".join(
            str(c) for c in (res.get("required_controls") or res.get("controls") or [])[:8]
        )
        await asyncio.to_thread(
            pb.knowledge_lake.index_mission_lesson,
            settings=settings,
            mission_id=mission_id,
            category="security_spec",
            topic="crypto-spec" if needs_crypto else "security-spec",
            language=pre_target_lang,
            summary=f"Security spec ({build_tier}): {sec_controls or 'baseline controls'}",
            details={
                "build_tier": build_tier,
                "needs_crypto_controls": needs_crypto,
            },
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug(
            "Knowledge Lake security spec write skipped for %s: %s",
            mission_id,
            type(exc).__name__,
        )


async def _record_visual_design_ready(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    res: dict[str, Any],
    record_support_agent_action: Any,
) -> None:
    metadata["visual_design_brief"] = res
    payload = {
        "experience_kind": res.get("experience_kind"),
        "source": res.get("source"),
        "user_story_count": len(res.get("user_stories") or []),
        "user_journey_count": len(res.get("user_journeys") or []),
    }
    append_chain_event(
        metadata,
        event_type="MISSION_VISUAL_DESIGN_READY",
        agent_id="AGENT-42-DESIGNER",
        details=payload,
    )
    await record_support_agent_action(
        app,
        mission_id=mission_id,
        mission=mission,
        agent_id="AGENT-42-DESIGNER",
        event_type="MISSION_VISUAL_DESIGN_READY",
        payload_summary=payload,
    )
    try:
        from ..protocol_bus_producer import send_omega_message

        await asyncio.to_thread(
            send_omega_message,
            settings=settings,
            sender="AGENT-42-DESIGNER",
            recipient="broadcast",
            user_intent=f"visual design brief ready ({res.get('experience_kind')})",
            visual_blueprint={
                "mission_id": mission_id,
                "experience_kind": res.get("experience_kind"),
                "user_story_count": payload["user_story_count"],
                "user_journey_count": payload["user_journey_count"],
            },
            correlation_id=f"omega-{mission_id}-visual-design",
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug(
            "Omega visual design dispatch skipped for %s: %s",
            mission_id,
            type(exc).__name__,
        )


async def _ensure_security_and_visual_briefs(
    *,
    app: Any,
    settings: Any,
    pb: Any,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    prompt_text: str,
    pre_target_lang: str,
    build_tier: str,
    mtype: str,
    fc: dict[str, Any] | None,
    mc: dict[str, Any] | None,
    exp_scope: dict[str, Any],
    record_support_agent_action: Any,
) -> None:
    from ..experience_design import generate_visual_design_brief
    from ..security_engineering import (
        detect_security_scope,
        generate_security_architecture_spec,
    )

    raw_dossier = metadata.get("standards_dossier")
    dossier = raw_dossier if isinstance(raw_dossier, dict) else None
    sec_scope = detect_security_scope(
        prompt=prompt_text,
        target_language=pre_target_lang,
        build_tier=build_tier,
        mission_type=mtype,
        feature_contract=fc,
        standards_dossier=dossier,
    )
    metadata["security_scope"] = sec_scope
    pre_tasks: list[tuple[str, Any]] = []
    if (
        sec_scope.get("needs_security_spec")
        and _setting_bool(settings, "security_engineering_enabled", True)
        and not isinstance(metadata.get("security_architecture_spec"), dict)
    ):
        pre_tasks.append(
            (
                "security",
                generate_security_architecture_spec(
                    mission_id=mission_id,
                    prompt=prompt_text,
                    target_language=pre_target_lang,
                    build_tier=build_tier,
                    mission_type=mtype,
                    standards_dossier=dossier,
                    feature_contract=fc,
                    mission_contract=mc,
                    scope=sec_scope,
                    settings=settings,
                ),
            )
        )
    if (
        exp_scope.get("needs_visual_design")
        and _setting_bool(settings, "visual_qc_enabled", True)
        and not isinstance(metadata.get("visual_design_brief"), dict)
    ):
        pre_tasks.append(
            (
                "visual",
                generate_visual_design_brief(
                    mission_id=mission_id,
                    prompt=prompt_text,
                    target_language=pre_target_lang,
                    feature_contract=fc,
                    mission_contract=mc,
                    scope=exp_scope,
                    settings=settings,
                ),
            )
        )
    if not pre_tasks:
        return
    pre_results = await asyncio.gather(*(coro for _k, coro in pre_tasks))
    for (key, _), res in zip(pre_tasks, pre_results, strict=True):
        if not isinstance(res, dict):
            continue
        if key == "security":
            await _record_security_spec_ready(
                app=app,
                settings=settings,
                pb=pb,
                mission=mission,
                mission_id=mission_id,
                metadata=metadata,
                res=res,
                build_tier=build_tier,
                sec_scope=sec_scope,
                pre_target_lang=pre_target_lang,
                record_support_agent_action=record_support_agent_action,
            )
        elif key == "visual":
            await _record_visual_design_ready(
                app=app,
                settings=settings,
                mission=mission,
                mission_id=mission_id,
                metadata=metadata,
                res=res,
                record_support_agent_action=record_support_agent_action,
            )


async def _ensure_audio_brief(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    prompt_text: str,
    pre_target_lang: str,
    fc: dict[str, Any] | None,
    mc: dict[str, Any] | None,
    exp_scope: dict[str, Any],
    record_support_agent_action: Any,
) -> None:
    from ..experience_design import generate_audio_design_brief

    if not (
        exp_scope.get("needs_audio_design")
        and _setting_bool(settings, "audio_design_enabled", True)
        and not isinstance(metadata.get("audio_design_brief"), dict)
    ):
        return
    raw_vis = metadata.get("visual_design_brief")
    audio_brief = await generate_audio_design_brief(
        mission_id=mission_id,
        prompt=prompt_text,
        target_language=pre_target_lang,
        feature_contract=fc,
        mission_contract=mc,
        scope=exp_scope,
        visual_brief=raw_vis if isinstance(raw_vis, dict) else None,
    )
    metadata["audio_design_brief"] = audio_brief
    payload = {
        "experience_kind": audio_brief.get("experience_kind"),
        "source": audio_brief.get("source"),
        "sfx_cue_count": len(audio_brief.get("sfx_catalog") or []),
    }
    append_chain_event(
        metadata,
        event_type="MISSION_AUDIO_DESIGN_READY",
        agent_id="AGENT-43-AUDIO",
        details=payload,
    )
    await record_support_agent_action(
        app,
        mission_id=mission_id,
        mission=mission,
        agent_id="AGENT-43-AUDIO",
        event_type="MISSION_AUDIO_DESIGN_READY",
        payload_summary=payload,
    )
    try:
        from ..protocol_bus_producer import send_beta_result

        await asyncio.to_thread(
            send_beta_result,
            settings=settings,
            sender="AGENT-43-AUDIO",
            recipient="broadcast",
            logicnode_id=f"{mission_id}-audio-design",
            confidence_score=1.0,
            source_language=pre_target_lang,
            payload={"mission_id": mission_id, **payload},
            correlation_id=f"beta-{mission_id}-audio-design",
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("Beta audio design dispatch skipped for %s: %s", mission_id, type(exc).__name__)


async def _ensure_specialty_briefs(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    role_plan: dict[str, Any],
    pod_manager_agent_id: str,
    pre_target_lang: str,
) -> None:
    from ..expanded_roles import generate_prebuild_specialty_briefs
    from .base import _resolve_data_classification

    if not (role_plan.get("selected_roles") and not isinstance(metadata.get("specialty_briefs"), dict)):
        return
    raw_fc = metadata.get("feature_contract")
    exp_fc = raw_fc if isinstance(raw_fc, dict) else None
    exp_prompt = str(getattr(mission, "prompt", "") or "")
    exp_tier = str(metadata.get("build_tier") or "full_v1")
    briefs = await generate_prebuild_specialty_briefs(
        mission_id=mission_id,
        role_plan=role_plan,
        prompt=exp_prompt,
        target_language=pre_target_lang,
        build_tier=exp_tier,
        feature_contract=exp_fc,
        use_llm=bool(
            _setting_bool(settings, "expanded_roles_llm_enabled", False)
            or exp_tier == "enterprise_grade"
        ),
        source_code=str(metadata.get("source_code") or ""),
        data_classification=_resolve_data_classification(mission, metadata),
    )
    if not briefs:
        return
    metadata["specialty_briefs"] = briefs
    if isinstance(briefs.get("AGENT-44-ARCHITECT"), dict):
        metadata["architecture_blueprint"] = briefs["AGENT-44-ARCHITECT"]
    lead_agent = "AGENT-44-ARCHITECT" if "AGENT-44-ARCHITECT" in briefs else "AGENT-02-CEO"
    append_chain_event(
        metadata,
        event_type="MISSION_SPECIALTY_BRIEFS_READY",
        agent_id=lead_agent,
        details={"role_count": len(briefs), "roles": sorted(briefs.keys())},
    )
    try:
        from ..audit_events import record_support_agent_action as record_exp_action

        for brief_aid in sorted(briefs.keys()):
            await record_exp_action(
                app,
                mission_id=mission_id,
                mission=mission,
                agent_id=brief_aid,
                event_type="MISSION_SPECIALTY_BRIEF_READY",
                payload_summary={
                    "source": (briefs[brief_aid] or {}).get("source"),
                    "directive_count": len((briefs[brief_aid] or {}).get("directives") or []),
                },
            )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("Specialty brief audit writes skipped for %s: %s", mission_id, type(exc).__name__)
    if "AGENT-44-ARCHITECT" in briefs:
        try:
            from ..protocol_bus_producer import send_alpha_directive

            await asyncio.to_thread(
                send_alpha_directive,
                settings=settings,
                sender="AGENT-44-ARCHITECT",
                recipient=pod_manager_agent_id,
                target_pod=str(metadata.get("assigned_pod") or "Pod A"),
                directive_type="architecture_blueprint",
                directive={
                    "mission_id": mission_id,
                    "directives": (briefs["AGENT-44-ARCHITECT"] or {}).get("directives") or [],
                },
                correlation_id=f"alpha-{mission_id}-architect",
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("Alpha architect dispatch skipped for %s: %s", mission_id, type(exc).__name__)
    try:
        from ..protocol_bus_producer import send_sigma_knowledge

        await asyncio.to_thread(
            send_sigma_knowledge,
            settings=settings,
            sender=lead_agent,
            recipient="broadcast",
            knowledge_type="specialty_briefs",
            embedding_ref=f"specialty-briefs:{mission_id}",
            relevance_scope=pre_target_lang,
            content={
                "mission_id": mission_id,
                "roles": sorted(briefs.keys()),
                "role_count": len(briefs),
            },
            correlation_id=f"sigma-{mission_id}-specialty-briefs",
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug(
            "Sigma specialty briefs dispatch skipped for %s: %s",
            mission_id,
            type(exc).__name__,
        )


async def _prepare_prebuild_dossiers_and_briefs(
    *,
    app: Any,
    settings: Any,
    mission: Any,
    mission_id: str,
    metadata: dict[str, Any],
    pod_manager_agent_id: str,
    pre_output_mode: str,
    pre_target_lang: str,
) -> None:
    """Populate HW profile, standards dossier, security spec, experience briefs, and expanded roles."""
    pb = _pb()
    if pre_output_mode != "ANALYZE_ONLY":
        from ..audit_events import record_support_agent_action
        from ..build_tiers import resolve_build_tier
        from ..experience_design import detect_experience_scope

        raw_fc = metadata.get("feature_contract")
        fc = raw_fc if isinstance(raw_fc, dict) else None
        raw_mc = metadata.get("mission_contract")
        mc = raw_mc if isinstance(raw_mc, dict) else None
        prompt_text = str(getattr(mission, "prompt", "") or "")
        mtype = str(metadata.get("mission_type") or "BUILD_NEW")
        build_tier = resolve_build_tier(
            prompt_text,
            depth_mode=str(metadata.get("depth_mode") or getattr(mission, "depth_mode", "") or ""),
            feature_contract=fc,
            explicit_build_tier=str(metadata.get("build_tier") or "").strip() or None,
        )
        metadata["build_tier"] = build_tier
        await _ensure_hw_profile_dossier(
            app=app,
            mission=mission,
            mission_id=mission_id,
            metadata=metadata,
            pre_target_lang=pre_target_lang,
            mtype=mtype,
            prompt_text=prompt_text,
            record_support_agent_action=record_support_agent_action,
        )
        await _ensure_standards_dossier(
            app=app,
            settings=settings,
            pb=pb,
            mission=mission,
            mission_id=mission_id,
            metadata=metadata,
            prompt_text=prompt_text,
            pre_target_lang=pre_target_lang,
            build_tier=build_tier,
            mtype=mtype,
            fc=fc,
            mc=mc,
            record_support_agent_action=record_support_agent_action,
        )
        exp_scope = detect_experience_scope(
            prompt=prompt_text,
            target_language=pre_target_lang,
            mission_type=mtype,
            feature_contract=fc,
            mission_contract=mc,
        )
        metadata["experience_scope"] = exp_scope
        await _ensure_security_and_visual_briefs(
            app=app,
            settings=settings,
            pb=pb,
            mission=mission,
            mission_id=mission_id,
            metadata=metadata,
            prompt_text=prompt_text,
            pre_target_lang=pre_target_lang,
            build_tier=build_tier,
            mtype=mtype,
            fc=fc,
            mc=mc,
            exp_scope=exp_scope,
            record_support_agent_action=record_support_agent_action,
        )
        await _ensure_audio_brief(
            app=app,
            settings=settings,
            mission=mission,
            mission_id=mission_id,
            metadata=metadata,
            prompt_text=prompt_text,
            pre_target_lang=pre_target_lang,
            fc=fc,
            mc=mc,
            exp_scope=exp_scope,
            record_support_agent_action=record_support_agent_action,
        )

    role_plan = await pb._ensure_expanded_roles_and_pod_e(
        app=app,
        settings=settings,
        mission=mission,
        mission_id=mission_id,
        metadata=metadata,
        target_language=pre_target_lang,
    )
    if pre_output_mode != "ANALYZE_ONLY":
        await _ensure_specialty_briefs(
            app=app,
            settings=settings,
            mission=mission,
            mission_id=mission_id,
            metadata=metadata,
            role_plan=role_plan,
            pod_manager_agent_id=pod_manager_agent_id,
            pre_target_lang=pre_target_lang,
        )
