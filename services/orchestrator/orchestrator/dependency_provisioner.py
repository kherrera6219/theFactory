"""Offline dependency provisioning service and cache manifest builder (Phase 4).

Separates untrusted project dependency acquisition into two isolated steps:
1. Provision (network-enabled for allow-listed registries, NO execution of
   project code, setup.py, npm postinstall scripts, or Gradle scripts) -> writes
   content-addressed artifacts and ``provisioning_manifest.v1`` into ``dep-cache``.
2. Execute (``--network=none`` sandbox in ``sandbox_exec.py``) -> mounts the
   mission's ``dep_cache_dir`` read-only at ``/deps:ro`` with offline ecosystem
   environment variables.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import tempfile
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from shared_runtime.tracing import inject_trace_headers

from .dependency_provisioner_api import (
    ProvisionRequest,
    _authorize,
    _expected_service_key,
    _is_strict_environment,
    _provisioner_url,
    _sanitize_provision_workspace_dir,
    build_provisioner_app,
)
from .dependency_provisioner_ecosystems import (
    build_ecosystem_mirror_env,
    validate_ecosystem_manifest_registries,
)
from .dependency_provisioner_manifests import (
    _ECOSYSTEM_BY_LANGUAGE,
    _FORBIDDEN_NPM_SPEC_PREFIXES,
    _FORBIDDEN_PIP_VCS_PREFIXES,
    _LANGUAGE_BY_MANIFEST,
    _VENDORED_TEST_PACKAGES,
    _WINDOWS_DRIVE_RE,
    ALLOWED_REGISTRIES,
    PROVISIONING_MANIFEST_SCHEMA_VERSION,
    ProvisionedPackage,
    _detect_gradle_unpinned_warnings,
    _looks_like_local_path,
    _parse_cargo_toml,
    _parse_composer_json,
    _parse_csproj,
    _parse_gemfile,
    _parse_go_mod,
    _parse_package_json,
    _parse_pom_xml,
    _parse_pyproject_toml,
    _parse_requirements_txt,
    _sanitize_requirements_file,
    _validate_npm_spec_value,
    _validate_package_json_deps,
    _validate_package_lock_deps,
    _validate_requirement_line,
    build_provision_command,
    check_provisioning_policy,
    is_regulated_classification,
    normalize_package_name,
    offline_sandbox_env,
    scan_workspace_manifests,
    validate_registry_url,
)
from .dependency_provisioner_shared_cache import maybe_provision_via_shared_cache
from .dependency_provisioner_unpack import (
    _ALLOWED_PM_BIN_MAP,
    _ALLOWED_PM_ENV_EXACT,
    _ALLOWED_PM_ENV_EXACT_UPPER,
    _ALLOWED_PM_ENV_PREFIXES,
    _MAX_WHEEL_MEMBER_BYTES,
    _MAX_WHEEL_TOTAL_BYTES,
    _SAFE_CLI_ARG_RE,
    _WHEEL_CHUNK_BYTES,
    _default_dep_cache_root,
    _find_cached_artifact,
    _is_vendored_satisfaction,
    _run_no_exec_command,
    _safe_cache_key,
    _sanitize_provision_command,
    _sanitized_pm_env,
    _sha256_file,
    _stage_npm_manifest_files,
    _unpack_npm_packages_impl,
    _unpack_python_wheels_impl,
)
from .sandbox_paths import make_workspace_readable

LOGGER = logging.getLogger(__name__)


def _unpack_python_wheels(mission_cache_dir: Path) -> int:
    """Delegate wheel extraction using this module's size bounds (monkeypatch-safe)."""
    return _unpack_python_wheels_impl(
        mission_cache_dir,
        max_member_bytes=_MAX_WHEEL_MEMBER_BYTES,
        max_total_bytes=_MAX_WHEEL_TOTAL_BYTES,
        chunk_bytes=_WHEEL_CHUNK_BYTES,
    )


def _unpack_npm_packages(
    mission_cache_dir: Path,
    ws: Path,
    warnings: list[str],
    *,
    internal_mirror_url: str = "",
    regulated: bool = False,
) -> int:
    """Delegate npm install using this module's ``_run_no_exec_command`` (monkeypatch-safe)."""
    return _unpack_npm_packages_impl(
        mission_cache_dir,
        ws,
        warnings,
        internal_mirror_url=internal_mirror_url,
        regulated=regulated,
        run_command_fn=_run_no_exec_command,
    )


def _prepare_workspace_provisioning_context(
    workspace_dir: str | Path,
    *,
    mission_id: str,
    language: str | None = None,
    data_classification: str = "TIER_1_INTERNAL",
    dep_cache_root: str | Path | None = None,
    internal_mirror_url: str = "",
    declared_dependencies: Iterable[str] = (),
) -> tuple[Path, list[dict[str, Any]], list[str], list[str], str, Path, str, bool, str]:
    ws_abs = os.path.normpath(os.path.abspath(str(workspace_dir)))
    if not os.path.isdir(ws_abs):
        raise FileNotFoundError(f"Workspace directory not found: {ws_abs}")
    ws = Path(ws_abs)

    deps, manifests, warnings = scan_workspace_manifests(
        ws,
        language_hint=language,
        declared_dependencies=declared_dependencies,
    )
    inferred_lang = str(language or "").strip().lower()
    if not inferred_lang and manifests:
        inferred_lang = _LANGUAGE_BY_MANIFEST.get(Path(manifests[0]).name.lower(), "python")
    inferred_lang = inferred_lang or "python"

    root = Path(dep_cache_root) if dep_cache_root is not None else _default_dep_cache_root()
    root_abs = os.path.abspath(str(root))
    cache_abs = os.path.normpath(os.path.join(root_abs, _safe_cache_key(mission_id)))
    if not cache_abs.startswith(root_abs + os.sep):
        raise ValueError("Invalid cache path escapes dep_cache_root")
    mission_cache_dir = Path(cache_abs)
    try:
        mission_cache_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        warnings.append(f"dep cache directory not writable ({exc}); continuing read-only")

    mirror = str(
        internal_mirror_url or os.getenv("DEPENDENCY_PROVISIONER_INTERNAL_MIRROR_URL", "")
    ).strip()
    policy_ok, policy_reason = check_provisioning_policy(
        data_classification,
        internal_mirror_url=mirror,
    )
    return (
        ws,
        deps,
        manifests,
        warnings,
        inferred_lang,
        mission_cache_dir,
        cache_abs,
        policy_ok,
        policy_reason,
    )


def _provision_workspace_offline(
    workspace_dir: str | Path,
    *,
    mission_id: str,
    workspace_id: str = "",
    language: str | None = None,
    data_classification: str = "TIER_1_INTERNAL",
    dep_cache_root: str | Path | None = None,
    internal_mirror_url: str = "",
    declared_dependencies: Iterable[str] = (),
) -> dict[str, Any]:
    (
        _ws,
        deps,
        manifests,
        warnings,
        inferred_lang,
        mission_cache_dir,
        cache_abs,
        policy_ok,
        policy_reason,
    ) = _prepare_workspace_provisioning_context(
        workspace_dir,
        mission_id=mission_id,
        language=language,
        data_classification=data_classification,
        dep_cache_root=dep_cache_root,
        internal_mirror_url=internal_mirror_url,
        declared_dependencies=declared_dependencies,
    )
    return _finalize_provisioning_manifest(
        mission_id=mission_id,
        workspace_id=workspace_id,
        data_classification=data_classification,
        inferred_lang=inferred_lang,
        deps=deps,
        manifests=manifests,
        warnings=warnings,
        mission_cache_dir=mission_cache_dir,
        cache_abs=cache_abs,
        policy_ok=policy_ok,
        policy_reason=policy_reason,
    )


def _prepare_python_req_file(
    *,
    ws: Path,
    manifest_arg: str,
    mission_cache_dir: Path,
    mirror: str,
    regulated: bool,
    warnings: list[str],
) -> tuple[bool, str]:
    req_candidate = (ws / manifest_arg).resolve()
    ws_real = Path(os.path.realpath(str(ws)))
    if not (ws_real in req_candidate.parents and req_candidate.is_file()):
        warnings.append(f"requirements manifest escapes workspace or missing: {manifest_arg!r}")
        return True, manifest_arg
    staged_req, _rejections = _sanitize_requirements_file(
        req_candidate,
        mission_cache_dir / "_pip_stage",
        internal_mirror_url=mirror,
        regulated=regulated,
        warnings=warnings,
    )
    if staged_req is None:
        warnings.append("no valid requirements remained after policy sanitization; skipping pip fetch")
        return True, manifest_arg
    return False, str(staged_req)


def _prepare_python_packages(
    fetch_packages: list[str],
    *,
    mirror: str,
    regulated: bool,
    warnings: list[str],
) -> tuple[bool, list[str]]:
    safe_pkgs: list[str] = []
    for pkg in fetch_packages:
        safe_line, rej = _validate_requirement_line(
            str(pkg),
            internal_mirror_url=mirror,
            regulated=regulated,
        )
        if rej:
            warnings.append(rej)
        elif safe_line:
            safe_pkgs.append(safe_line)
    return (not safe_pkgs), safe_pkgs


def _prepare_sanitized_fetch(
    *,
    ws: Path,
    inferred_lang: str,
    manifests: list[str],
    deps: list[dict[str, Any]],
    mission_cache_dir: Path,
    mirror: str,
    regulated: bool,
    warnings: list[str],
) -> tuple[bool, str, list[str]]:
    manifest_arg = manifests[0] if manifests else ""
    fetch_packages = [d["name"] for d in deps]
    if inferred_lang == "python" and manifest_arg.endswith(".txt"):
        skip_fetch, manifest_arg = _prepare_python_req_file(
            ws=ws,
            manifest_arg=manifest_arg,
            mission_cache_dir=mission_cache_dir,
            mirror=mirror,
            regulated=regulated,
            warnings=warnings,
        )
        return skip_fetch, manifest_arg, fetch_packages
    if inferred_lang == "python":
        skip_fetch, fetch_packages = _prepare_python_packages(
            fetch_packages,
            mirror=mirror,
            regulated=regulated,
            warnings=warnings,
        )
        return skip_fetch, manifest_arg, fetch_packages
    if inferred_lang in {"javascript", "typescript"}:
        npm_errors: list[str] = []
        pkg_path = ws / "package.json"
        lock_path = ws / "package-lock.json"
        if pkg_path.is_symlink() or lock_path.is_symlink():
            warnings.append("rejected symlinked npm manifest in workspace")
            return True, manifest_arg, fetch_packages
        if pkg_path.is_file():
            npm_errors.extend(
                _validate_package_json_deps(
                    pkg_path,
                    internal_mirror_url=mirror,
                    regulated=regulated,
                )
            )
        if lock_path.is_file():
            npm_errors.extend(
                _validate_package_lock_deps(
                    lock_path,
                    internal_mirror_url=mirror,
                    regulated=regulated,
                )
            )
        if npm_errors:
            warnings.extend(npm_errors)
            return True, manifest_arg, fetch_packages
        return False, manifest_arg, fetch_packages

    eco_errors = validate_ecosystem_manifest_registries(
        ws,
        inferred_lang,
        internal_mirror_url=mirror,
        regulated=regulated,
    )
    if eco_errors:
        warnings.extend(eco_errors)
        return True, manifest_arg, fetch_packages
    return False, manifest_arg, fetch_packages


def _build_fetch_cwd_and_env(
    *,
    ws: Path,
    inferred_lang: str,
    mission_cache_dir: Path,
    mirror: str,
) -> tuple[Path, dict[str, str]]:
    fetch_cwd = ws
    extra_env: dict[str, str] = {
        "HOME": os.environ.get("HOME") or tempfile.gettempdir(),
        "PIP_CACHE_DIR": os.environ.get("PIP_CACHE_DIR")
        or str(Path(tempfile.gettempdir()) / "pip-cache"),
        "NPM_CONFIG_IGNORE_SCRIPTS": "true",
        "PIP_ONLY_BINARY": ":all:",
        "PIP_NO_BUILD_ISOLATION": "1",
    }
    if inferred_lang in {"javascript", "typescript"}:
        stage_dir = mission_cache_dir / "_npm_stage"
        _stage_npm_manifest_files(ws, stage_dir)
        fetch_cwd = stage_dir
        extra_env["NPM_CONFIG_USERCONFIG"] = os.devnull
        extra_env["NPM_CONFIG_GLOBALCONFIG"] = os.devnull
    clean_env = _sanitized_pm_env(extra_env)
    if mirror and inferred_lang == "python":
        clean_env["PIP_INDEX_URL"] = mirror
    elif mirror and inferred_lang in {"javascript", "typescript"}:
        clean_env["NPM_CONFIG_REGISTRY"] = mirror
    elif mirror:
        clean_env.update(
            build_ecosystem_mirror_env(
                language=inferred_lang,
                mission_cache_dir=mission_cache_dir,
                mirror=mirror,
            )
        )
    return fetch_cwd, clean_env


def _execute_provision_fetch(
    *,
    ws: Path,
    inferred_lang: str,
    manifests: list[str],
    deps: list[dict[str, Any]],
    mission_cache_dir: Path,
    mirror: str,
    regulated: bool,
    warnings: list[str],
    fetcher: Callable[[list[str], Path, dict[str, str]], tuple[int, str, str]] | None,
) -> None:
    skip_fetch, manifest_arg, fetch_packages = _prepare_sanitized_fetch(
        ws=ws,
        inferred_lang=inferred_lang,
        manifests=manifests,
        deps=deps,
        mission_cache_dir=mission_cache_dir,
        mirror=mirror,
        regulated=regulated,
        warnings=warnings,
    )
    if skip_fetch:
        return
    fetch_cmd = build_provision_command(
        inferred_lang,
        cache_dir=mission_cache_dir,
        manifest_file=manifest_arg,
        packages=fetch_packages,
        only_binary=True,
    )
    if not fetch_cmd:
        return
    try:
        fetch_cwd, clean_env = _build_fetch_cwd_and_env(
            ws=ws,
            inferred_lang=inferred_lang,
            mission_cache_dir=mission_cache_dir,
            mirror=mirror,
        )
    except ValueError as exc:
        warnings.append(str(exc))
        return
    run_fetch = fetcher or (lambda cmd, cwd, env: _run_no_exec_command(cmd, cwd=cwd, env=env))
    rc, _stdout, stderr = run_fetch(fetch_cmd, fetch_cwd, clean_env)
    if rc == 0:
        return
    lower_err = stderr.lower()
    if "no matching distribution" in lower_err or "only-binary" in lower_err or "sdist" in lower_err:
        warnings.append("source distribution skipped (--only-binary=:all:): needs_build")
    elif stderr.strip():
        warnings.append(f"provision fetch exited {rc}: {stderr.strip()[:240]}")


def _run_post_fetch_unpacks(
    *,
    ws: Path,
    inferred_lang: str,
    mission_cache_dir: Path,
    execute_fetch: bool,
    policy_ok: bool,
    mirror: str,
    regulated: bool,
    warnings: list[str],
) -> None:
    if not mission_cache_dir.exists():
        return
    if inferred_lang == "python":
        try:
            _unpack_python_wheels(mission_cache_dir)
        except (OSError, ValueError) as exc:
            warnings.append(f"python wheel unpack skipped ({exc})")
    elif (
        inferred_lang in {"javascript", "typescript"}
        and execute_fetch
        and policy_ok
        and (ws / "package.json").is_file()
        and not (mission_cache_dir / "node_modules").is_dir()
    ):
        try:
            _unpack_npm_packages(
                mission_cache_dir,
                ws,
                warnings,
                internal_mirror_url=mirror,
                regulated=regulated,
            )
        except OSError as exc:
            warnings.append(f"npm offline unpack skipped ({exc})")
    try:
        make_workspace_readable(mission_cache_dir, workspace_root=str(mission_cache_dir.parent))
    except OSError:
        pass


def _run_provision_core(
    *,
    ws: Path,
    deps: list[dict[str, Any]],
    manifests: list[str],
    warnings: list[str],
    inferred_lang: str,
    mission_cache_dir: Path,
    cache_abs: str,
    policy_ok: bool,
    policy_reason: str,
    mission_id: str,
    workspace_id: str,
    data_classification: str,
    mirror: str,
    execute_fetch: bool,
    fetcher: Callable[[list[str], Path, dict[str, str]], tuple[int, str, str]] | None,
) -> dict[str, Any]:
    all_cached_or_vendored = bool(deps) and all(
        _is_vendored_satisfaction(str(d["name"]), inferred_lang)
        or _find_cached_artifact(
            mission_cache_dir,
            str(d["name"]),
            str(d.get("ecosystem") or _ECOSYSTEM_BY_LANGUAGE.get(inferred_lang, "generic")),
        )
        is not None
        for d in deps
    )
    regulated = is_regulated_classification(data_classification)
    if execute_fetch and policy_ok and deps and not all_cached_or_vendored:
        _execute_provision_fetch(
            ws=ws,
            inferred_lang=inferred_lang,
            manifests=manifests,
            deps=deps,
            mission_cache_dir=mission_cache_dir,
            mirror=mirror,
            regulated=regulated,
            warnings=warnings,
            fetcher=fetcher,
        )
    _run_post_fetch_unpacks(
        ws=ws,
        inferred_lang=inferred_lang,
        mission_cache_dir=mission_cache_dir,
        execute_fetch=execute_fetch,
        policy_ok=policy_ok,
        mirror=mirror,
        regulated=regulated,
        warnings=warnings,
    )
    return _finalize_provisioning_manifest(
        mission_id=mission_id,
        workspace_id=workspace_id,
        data_classification=data_classification,
        inferred_lang=inferred_lang,
        deps=deps,
        manifests=manifests,
        warnings=warnings,
        mission_cache_dir=mission_cache_dir,
        cache_abs=cache_abs,
        policy_ok=policy_ok,
        policy_reason=policy_reason,
    )


def provision_workspace_dependencies(
    workspace_dir: str | Path,
    *,
    mission_id: str,
    workspace_id: str = "",
    language: str | None = None,
    data_classification: str = "TIER_1_INTERNAL",
    dep_cache_root: str | Path | None = None,
    internal_mirror_url: str = "",
    declared_dependencies: Iterable[str] = (),
    execute_fetch: bool = False,
    fetcher: Callable[[list[str], Path, dict[str, str]], tuple[int, str, str]] | None = None,
    shared_by_manifest: bool | None = None,
) -> dict[str, Any]:
    """Provision dependencies for *workspace_dir* without running any project code."""
    (
        ws, deps, manifests, warnings, inferred_lang, mission_cache_dir, cache_abs,
        policy_ok, policy_reason,
    ) = _prepare_workspace_provisioning_context(
        workspace_dir, mission_id=mission_id, language=language,
        data_classification=data_classification, dep_cache_root=dep_cache_root,
        internal_mirror_url=internal_mirror_url, declared_dependencies=declared_dependencies,
    )
    mirror = str(
        internal_mirror_url or os.getenv("DEPENDENCY_PROVISIONER_INTERNAL_MIRROR_URL", "")
    ).strip()
    root_dir = Path(dep_cache_root) if dep_cache_root is not None else _default_dep_cache_root()
    shared_res = maybe_provision_via_shared_cache(
        ws=ws, manifests=manifests, inferred_lang=inferred_lang,
        data_classification=data_classification, dep_cache_root=root_dir,
        declared_dependencies=declared_dependencies, mission_id=mission_id,
        workspace_id=workspace_id, warnings=warnings, explicit_flag=shared_by_manifest,
        runner_fn=lambda c_dir, c_abs: _run_provision_core(
            ws=ws, deps=deps, manifests=manifests, warnings=warnings,
            inferred_lang=inferred_lang, mission_cache_dir=c_dir, cache_abs=c_abs,
            policy_ok=policy_ok, policy_reason=policy_reason, mission_id=mission_id,
            workspace_id=workspace_id, data_classification=data_classification,
            mirror=mirror, execute_fetch=execute_fetch, fetcher=fetcher,
        ),
    )
    if shared_res is not None:
        return shared_res
    return _run_provision_core(
        ws=ws, deps=deps, manifests=manifests, warnings=warnings,
        inferred_lang=inferred_lang, mission_cache_dir=mission_cache_dir, cache_abs=cache_abs,
        policy_ok=policy_ok, policy_reason=policy_reason, mission_id=mission_id,
        workspace_id=workspace_id, data_classification=data_classification,
        mirror=mirror, execute_fetch=execute_fetch, fetcher=fetcher,
    )


def _finalize_provisioning_manifest(
    *,
    mission_id: str,
    workspace_id: str,
    data_classification: str,
    inferred_lang: str,
    deps: list[dict[str, Any]],
    manifests: list[str],
    warnings: list[str],
    mission_cache_dir: Path,
    cache_abs: str,
    policy_ok: bool,
    policy_reason: str,
) -> dict[str, Any]:
    package_records: list[ProvisionedPackage] = []
    for entry in deps:
        pkg_name = str(entry["name"])
        pkg_ver = str(entry.get("version") or "latest")
        pkg_eco = str(entry.get("ecosystem") or _ECOSYSTEM_BY_LANGUAGE.get(inferred_lang, "generic"))
        pkg_scope = str(entry.get("scope") or "runtime")

        cached_file = _find_cached_artifact(mission_cache_dir, pkg_name, pkg_eco)
        vendored_ok = _is_vendored_satisfaction(pkg_name, inferred_lang)

        if not policy_ok and not vendored_ok and cached_file is None:
            package_records.append(
                ProvisionedPackage(
                    name=pkg_name,
                    version=pkg_ver,
                    ecosystem=pkg_eco,
                    status="blocked_by_policy",
                    reason="blocked_by_policy",
                    scope=pkg_scope,
                )
            )
            continue

        if cached_file is not None:
            package_records.append(
                ProvisionedPackage(
                    name=pkg_name,
                    version=pkg_ver,
                    ecosystem=pkg_eco,
                    sha256=_sha256_file(cached_file),
                    status="provisioned",
                    reason="cached_artifact",
                    cache_path=str(cached_file.relative_to(mission_cache_dir).as_posix()),
                    scope=pkg_scope,
                )
            )
            continue

        if vendored_ok:
            digest = hashlib.sha256(f"vendored:{inferred_lang}:{pkg_name}:{pkg_ver}".encode()).hexdigest()
            package_records.append(
                ProvisionedPackage(
                    name=pkg_name,
                    version=pkg_ver,
                    ecosystem=pkg_eco,
                    sha256=digest,
                    status="provisioned",
                    reason="vendored_sandbox_image",
                    scope=pkg_scope,
                )
            )
            continue

        needs_build = any("needs_build" in w for w in warnings)
        status = "needs_build" if needs_build else "not_in_registry"
        package_records.append(
            ProvisionedPackage(
                name=pkg_name,
                version=pkg_ver,
                ecosystem=pkg_eco,
                status=status,
                reason=status,
                scope=pkg_scope,
            )
        )

    pkg_dicts = [p.to_dict() for p in package_records]
    provisioned_names = [p.name for p in package_records if p.status == "provisioned"]
    unmet_reasons = {p.name: p.reason or p.status for p in package_records if p.status != "provisioned"}
    runtime_unmet = [
        p.name for p in package_records if p.scope == "runtime" and p.status != "provisioned"
    ]

    manifest = {
        "schema_version": PROVISIONING_MANIFEST_SCHEMA_VERSION,
        "mission_id": mission_id,
        "workspace_id": workspace_id or None,
        "language": inferred_lang,
        "data_classification": str(data_classification or "TIER_1_INTERNAL"),
        "policy_allowed": policy_ok,
        "policy_reason": policy_reason,
        "dep_cache_dir": str(mission_cache_dir),
        "manifests": manifests,
        "warnings": warnings,
        "packages": pkg_dicts,
        "provisioned_packages": provisioned_names,
        "unmet_reasons": unmet_reasons,
        "executable_with_cache": len(runtime_unmet) == 0,
        "offline_env": offline_sandbox_env(inferred_lang, deps_mount="/deps"),
        "allowed_registries": sorted(ALLOWED_REGISTRIES),
        "generated_at": datetime.now(UTC).isoformat(),
    }
    manifest_abs = os.path.normpath(os.path.join(cache_abs, "provisioning_manifest.json"))
    if not manifest_abs.startswith(cache_abs + os.sep):
        raise ValueError("Invalid manifest path escapes cache directory")
    manifest_path = Path(manifest_abs)
    try:
        manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        warnings.append(f"provisioning_manifest.json not persisted on read-only cache ({exc})")
    return manifest


async def request_workspace_provisioning(
    workspace_dir: str | Path,
    *,
    mission_id: str,
    workspace_id: str = "",
    language: str | None = None,
    data_classification: str = "TIER_1_INTERNAL",
    declared_dependencies: Iterable[str] = (),
    execute_fetch: bool = True,
    settings: Any = None,
) -> dict[str, Any]:
    """Provision dependencies via the dedicated ``dependency-provisioner`` service or locally."""
    base_url = _provisioner_url(settings)
    api_key = _expected_service_key(settings)
    if base_url and not api_key and _is_strict_environment(settings):
        raise RuntimeError(
            "DEPENDENCY_PROVISIONER_API_KEY must be set in production/staging "
            "when DEPENDENCY_PROVISIONER_URL is configured"
        )
    dep_list = [str(item).strip() for item in declared_dependencies if str(item).strip()]
    if base_url and api_key:
        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                resp = await client.post(
                    f"{base_url}/internal/provision",
                    json={
                        "workspace_dir": str(workspace_dir),
                        "mission_id": mission_id,
                        "workspace_id": workspace_id,
                        "language": str(language or ""),
                        "data_classification": str(data_classification or "TIER_1_INTERNAL"),
                        "declared_dependencies": dep_list,
                        "execute_fetch": bool(execute_fetch),
                    },
                    headers=inject_trace_headers({"Authorization": f"Bearer {api_key}"}),
                )
            if resp.status_code == 200:
                data = resp.json()
                if isinstance(data, dict):
                    return data
            LOGGER.warning(
                "dependency provisioner returned HTTP %s for %s; falling back to local cache scan",
                resp.status_code,
                mission_id,
            )
        except Exception as exc:
            LOGGER.warning(
                "dependency provisioner request failed for %s (%s); falling back to local cache scan",
                mission_id,
                exc,
            )

    return await asyncio.to_thread(
        _provision_workspace_offline,
        workspace_dir,
        mission_id=mission_id,
        workspace_id=workspace_id,
        language=language,
        data_classification=data_classification,
        declared_dependencies=dep_list,
    )


app, livez, provision_endpoint = build_provisioner_app(provision_workspace_dependencies)

__all__ = [
    "ALLOWED_REGISTRIES",
    "PROVISIONING_MANIFEST_SCHEMA_VERSION",
    "ProvisionRequest",
    "ProvisionedPackage",
    "_ALLOWED_PM_BIN_MAP",
    "_ALLOWED_PM_ENV_EXACT",
    "_ALLOWED_PM_ENV_EXACT_UPPER",
    "_ALLOWED_PM_ENV_PREFIXES",
    "_ECOSYSTEM_BY_LANGUAGE",
    "_FORBIDDEN_NPM_SPEC_PREFIXES",
    "_FORBIDDEN_PIP_VCS_PREFIXES",
    "_LANGUAGE_BY_MANIFEST",
    "_MAX_WHEEL_MEMBER_BYTES",
    "_MAX_WHEEL_TOTAL_BYTES",
    "_SAFE_CLI_ARG_RE",
    "_VENDORED_TEST_PACKAGES",
    "_WHEEL_CHUNK_BYTES",
    "_WINDOWS_DRIVE_RE",
    "_authorize",
    "_default_dep_cache_root",
    "_detect_gradle_unpinned_warnings",
    "_expected_service_key",
    "_finalize_provisioning_manifest",
    "_find_cached_artifact",
    "_is_vendored_satisfaction",
    "_looks_like_local_path",
    "_parse_cargo_toml",
    "_parse_composer_json",
    "_parse_csproj",
    "_parse_gemfile",
    "_parse_go_mod",
    "_parse_package_json",
    "_parse_pom_xml",
    "_parse_pyproject_toml",
    "_parse_requirements_txt",
    "_prepare_sanitized_fetch",
    "_prepare_workspace_provisioning_context",
    "_provision_workspace_offline",
    "_provisioner_url",
    "_run_no_exec_command",
    "_safe_cache_key",
    "_sanitize_provision_command",
    "_sanitize_provision_workspace_dir",
    "_sanitize_requirements_file",
    "_sanitized_pm_env",
    "_sha256_file",
    "_stage_npm_manifest_files",
    "_unpack_npm_packages",
    "_unpack_python_wheels",
    "_validate_npm_spec_value",
    "_validate_package_json_deps",
    "_validate_package_lock_deps",
    "_validate_requirement_line",
    "app",
    "build_provision_command",
    "check_provisioning_policy",
    "is_regulated_classification",
    "livez",
    "normalize_package_name",
    "offline_sandbox_env",
    "provision_endpoint",
    "provision_workspace_dependencies",
    "request_workspace_provisioning",
    "scan_workspace_manifests",
    "validate_registry_url",
]
