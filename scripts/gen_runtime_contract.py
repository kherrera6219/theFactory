#!/usr/bin/env python3
"""Generate deterministic TypeScript types from the runtime IPC JSON Schema.

Pure Python stdlib generator with zero extra dependencies.

Usage:
    .venv\\Scripts\\python.exe scripts/gen_runtime_contract.py
    .venv\\Scripts\\python.exe scripts/gen_runtime_contract.py --check
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SCHEMA_PATH = REPO_ROOT / "contracts" / "runtime" / "v1" / "runtime-ipc.schema.json"
DEFAULT_OUTPUT_PATH = (
    REPO_ROOT / "apps" / "mission-control" / "app" / "lib" / "types" / "runtime.gen.ts"
)

ENUM_TYPE_RENAMES: dict[str, str] = {
    "Verb": "RuntimeVerb",
    "TopologyProfile": "TopologyProfile",
    "RuntimeState": "RuntimeState",
    "ResponseStatus": "RuntimeResponseStatus",
    "ErrorCode": "RuntimeErrorCode",
    "RepairTarget": "RepairTarget",
}

INTERFACE_RENAMES: dict[str, str] = {
    "ProtocolVersion": "ProtocolVersion",
    "ProgressUpdate": "RuntimeProgressUpdate",
    "ExcludedPortRange": "ExcludedPortRange",
    "RuntimeEndpoints": "RuntimeEndpoints",
    "ProbeSnapshot": "RuntimeProbeSnapshot",
}

PAYLOAD_DEFS: tuple[str, ...] = (
    "ProbePayload",
    "InstallPayload",
    "StartPayload",
    "StatusPayload",
    "StopPayload",
    "RepairPayload",
    "RemovePayload",
    "CancelPayload",
)


def _ref_name(ref: str) -> str:
    prefix = "#/$defs/"
    if not ref.startswith(prefix):
        raise ValueError(f"Unsupported $ref target: {ref}")
    return ref[len(prefix) :]


def _ts_type_for_def_name(def_name: str) -> str:
    if def_name in ENUM_TYPE_RENAMES:
        return ENUM_TYPE_RENAMES[def_name]
    if def_name in INTERFACE_RENAMES:
        return INTERFACE_RENAMES[def_name]
    return def_name


def _ts_type(prop: dict[str, Any], defs: dict[str, Any]) -> str:
    if "$ref" in prop:
        target = _ref_name(prop["$ref"])
        target_schema = defs.get(target, {})
        if target not in ENUM_TYPE_RENAMES and target not in INTERFACE_RENAMES:
            if target_schema.get("type") == "string":
                return "string"
        return _ts_type_for_def_name(target)

    if "oneOf" in prop:
        return " | ".join(_ts_type(branch, defs) for branch in prop["oneOf"])

    if "const" in prop:
        return json.dumps(prop["const"])

    if "enum" in prop:
        return " | ".join(json.dumps(val) for val in prop["enum"])

    schema_type = prop.get("type")
    if schema_type == "string":
        return "string"
    if schema_type in ("integer", "number"):
        return "number"
    if schema_type == "boolean":
        return "boolean"
    if schema_type == "null":
        return "null"
    if schema_type == "array":
        items = prop.get("items", {})
        return f"{_ts_type(items, defs)}[]"
    if schema_type == "object":
        return "Record<string, unknown>"
    raise ValueError(f"Unsupported schema property definition: {prop!r}")


def _render_string_union(ts_name: str, values: list[Any]) -> str:
    members = " | ".join(json.dumps(val) for val in values)
    return f"export type {ts_name} = {members};"


def _render_interface(ts_name: str, schema_obj: dict[str, Any], defs: dict[str, Any]) -> list[str]:
    properties: dict[str, Any] = schema_obj.get("properties", {})
    if not properties:
        return [f"export type {ts_name} = Record<string, never>;"]

    required = set(schema_obj.get("required", []))
    lines = [f"export interface {ts_name} {{"]
    for prop_name, prop_schema in properties.items():
        optional_mark = "" if prop_name in required else "?"
        lines.append(f"  {prop_name}{optional_mark}: {_ts_type(prop_schema, defs)};")
    lines.append("}")
    return lines


def _extract_verb_payload_pairs(request_schema: dict[str, Any]) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for clause in request_schema.get("allOf", []):
        verb_const = (
            clause.get("if", {})
            .get("properties", {})
            .get("verb", {})
            .get("const")
        )
        payload_ref = (
            clause.get("then", {})
            .get("properties", {})
            .get("payload", {})
            .get("$ref")
        )
        if verb_const and payload_ref:
            pairs.append((str(verb_const), _ref_name(str(payload_ref))))
    return pairs


def _render_request_types(request_schema: dict[str, Any], defs: dict[str, Any]) -> list[str]:
    verb_payloads = _extract_verb_payload_pairs(request_schema)
    if not verb_payloads:
        raise ValueError("RuntimeRequest schema must define allOf if/then verb payload rules")

    lines = ["export interface RuntimeRequestPayloadMap {"]
    for verb, payload_def in verb_payloads:
        lines.append(f"  {verb}: {payload_def};")
    lines.append("}")
    lines.append("")

    base_required = set(request_schema.get("required", []))
    lines.append("export interface RuntimeRequestBase {")
    for prop_name, prop_schema in request_schema.get("properties", {}).items():
        if prop_name in ("verb", "payload"):
            continue
        optional_mark = "" if prop_name in base_required else "?"
        lines.append(f"  {prop_name}{optional_mark}: {_ts_type(prop_schema, defs)};")
    lines.append("}")
    lines.append("")

    lines.append("export type RuntimeRequest =")
    for index, (verb, payload_def) in enumerate(verb_payloads):
        suffix = ";" if index == len(verb_payloads) - 1 else ""
        lines.append(
            f'  | (RuntimeRequestBase & {{ verb: {json.dumps(verb)}; payload: {payload_def} }}){suffix}'
        )
    return lines


def generate_typescript(schema: dict[str, Any]) -> str:
    """Render deterministic TypeScript source from the runtime IPC JSON Schema."""
    protocol = schema["x-protocol"]
    defs: dict[str, Any] = schema["$defs"]

    lines: list[str] = [
        "/* eslint-disable */",
        "/**",
        " * This file was auto-generated by scripts/gen_runtime_contract.py.",
        " * Source of truth: contracts/runtime/v1/runtime-ipc.schema.json",
        " * Do not make direct changes to this file.",
        " */",
        "",
        f"export const RUNTIME_PROTOCOL_MAJOR = {int(protocol['major'])} as const;",
        f"export const RUNTIME_PROTOCOL_MINOR = {int(protocol['minor'])} as const;",
        f"export const RUNTIME_SUPPORTED_VERSIONS = {json.dumps(protocol['supported_versions'])} as const;",
        f"export const RUNTIME_MAX_FRAME_BYTES = {int(protocol['max_frame_bytes'])} as const;",
        f"export const RUNTIME_PIPE_PREFIX = {json.dumps(protocol['pipe_prefix'])} as const;",
        "",
    ]

    for def_name, ts_name in ENUM_TYPE_RENAMES.items():
        enum_values = defs[def_name]["enum"]
        lines.append(_render_string_union(ts_name, enum_values))
    lines.append("")

    for def_name, ts_name in INTERFACE_RENAMES.items():
        lines.extend(_render_interface(ts_name, defs[def_name], defs))
        lines.append("")

    for def_name in PAYLOAD_DEFS:
        lines.extend(_render_interface(def_name, defs[def_name], defs))
        lines.append("")

    lines.extend(_render_request_types(defs["RuntimeRequest"], defs))
    lines.append("")
    lines.extend(_render_interface("RuntimeResponse", defs["RuntimeResponse"], defs))
    lines.append("")

    return "\n".join(lines)


def run(schema_path: Path, output_path: Path, check: bool) -> int:
    """Generate or verify TypeScript bindings; return process exit code."""
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    rendered = generate_typescript(schema)
    rendered_bytes = rendered.encode("utf-8")

    if check:
        if not output_path.exists():
            print(
                f"ERROR: Generated runtime contract file is missing: {output_path}",
                file=sys.stderr,
            )
            return 1
        actual_bytes = output_path.read_bytes().replace(b"\r\n", b"\n")
        if actual_bytes != rendered_bytes:
            print(
                f"ERROR: Runtime contract drift detected in {output_path}. "
                "Re-run: .venv\\Scripts\\python.exe scripts/gen_runtime_contract.py",
                file=sys.stderr,
            )
            return 1
        return 0

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_bytes(rendered_bytes)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Generate TypeScript types from contracts/runtime/v1/runtime-ipc.schema.json."
    )
    parser.add_argument(
        "--schema",
        type=Path,
        default=DEFAULT_SCHEMA_PATH,
        help="Path to the runtime IPC JSON Schema file.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT_PATH,
        help="Path to write the generated TypeScript file.",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Exit non-zero if the generated output differs from the file on disk.",
    )
    args = parser.parse_args(argv)
    return run(args.schema, args.output, args.check)


if __name__ == "__main__":
    raise SystemExit(main())
