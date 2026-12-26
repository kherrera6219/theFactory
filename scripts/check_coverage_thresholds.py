from __future__ import annotations

import argparse
import sys
from pathlib import PurePosixPath
from typing import TYPE_CHECKING

from defusedxml import ElementTree as ET

if TYPE_CHECKING:
    from xml.etree.ElementTree import Element


def _normalize(path: str) -> str:
    return str(PurePosixPath(path.replace("\\", "/")))


def _parse_thresholds(items: list[str], option_name: str) -> dict[str, float]:
    thresholds: dict[str, float] = {}
    for item in items:
        if "=" not in item:
            raise ValueError(
                f"invalid {option_name} value: {item!r} (expected path=threshold)"
            )
        path, value = item.split("=", 1)
        normalized = _normalize(path.strip())
        if not normalized or normalized == ".":
            raise ValueError(
                f"invalid {option_name} value: {item!r} (expected path=threshold)"
            )
        thresholds[normalized] = float(value.strip())
    return thresholds


def _parse_module_thresholds(items: list[str]) -> dict[str, float]:
    return _parse_thresholds(items, "--module-threshold")


def _parse_package_thresholds(items: list[str]) -> dict[str, float]:
    return _parse_thresholds(items, "--package-threshold")


def _find_module_rate(file_rates: dict[str, float], module: str) -> float | None:
    direct_candidates = [module]
    if module.startswith("services/"):
        direct_candidates.append(module[len("services/") :])

    for candidate in direct_candidates:
        if candidate in file_rates:
            return file_rates[candidate]

    if module.startswith("shared_runtime/"):
        stripped = module[len("shared_runtime/") :]
        if stripped in file_rates:
            return file_rates[stripped]

    for candidate in direct_candidates:
        for path, rate in file_rates.items():
            if path.endswith(candidate):
                return rate
    return None


def _class_belongs_to_package(filename: str, prefix: str, service_dirs: set[str]) -> bool:
    if "/tests/" in filename or filename.startswith("tests/"):
        return False
    if prefix.startswith("services/"):
        stripped = prefix[len("services/") :]
        return filename.startswith(f"{prefix}/") or filename.startswith(f"{stripped}/")
    if prefix == "shared_runtime":
        if filename.startswith("shared_runtime/"):
            return True
        if filename.startswith("services/"):
            return False
        top_level = filename.split("/", 1)[0]
        return top_level not in service_dirs
    return filename.startswith(f"{prefix}/")


def _extract_class_metrics(root: Element) -> tuple[dict[str, float], dict[str, tuple[int, int]]]:
    file_rates: dict[str, float] = {}
    file_lines: dict[str, tuple[int, int]] = {}
    for class_node in root.findall(".//class"):
        filename = class_node.attrib.get("filename")
        if not filename:
            continue
        normalized = _normalize(filename)
        file_rates[normalized] = float(class_node.attrib.get("line-rate", "0.0")) * 100.0
        lines = class_node.findall("./lines/line")
        covered = sum(1 for line in lines if int(line.attrib.get("hits", "0")) > 0)
        file_lines[normalized] = (covered, len(lines))
    return file_rates, file_lines


def _check_global_thresholds(
    root: Element,
    line_threshold: float,
    branch_threshold: float,
    global_threshold: float,
) -> list[str]:
    lines_valid = int(root.attrib.get("lines-valid", "0"))
    lines_covered = int(root.attrib.get("lines-covered", "0"))
    branches_valid = int(root.attrib.get("branches-valid", "0"))
    branches_covered = int(root.attrib.get("branches-covered", "0"))

    line_percent = (lines_covered / lines_valid) * 100.0 if lines_valid > 0 else 0.0
    branch_percent = (
        (branches_covered / branches_valid) * 100.0 if branches_valid > 0 else 100.0
    )
    if branches_valid > 0:
        global_denominator = lines_valid + branches_valid
        global_numerator = lines_covered + branches_covered
    else:
        global_denominator = lines_valid
        global_numerator = lines_covered
    global_percent = (
        (global_numerator / global_denominator) * 100.0 if global_denominator > 0 else 0.0
    )

    failures: list[str] = []
    print(f"Line coverage: {line_percent:.2f}% (threshold {line_threshold:.2f}%)")
    print(f"Branch coverage: {branch_percent:.2f}% (threshold {branch_threshold:.2f}%)")
    print(f"Mixed coverage: {global_percent:.2f}% (threshold {global_threshold:.2f}%)")
    if line_percent < line_threshold:
        failures.append(
            f"line coverage {line_percent:.2f}% is below threshold {line_threshold:.2f}%"
        )
    if branch_percent < branch_threshold:
        failures.append(
            f"branch coverage {branch_percent:.2f}% is below threshold {branch_threshold:.2f}%"
        )
    if global_percent < global_threshold:
        failures.append(
            f"mixed coverage {global_percent:.2f}% is below threshold {global_threshold:.2f}%"
        )
    return failures


def _check_module_thresholds(
    file_rates: dict[str, float],
    module_thresholds: dict[str, float],
) -> list[str]:
    failures: list[str] = []
    for module, threshold in sorted(module_thresholds.items()):
        module_percent = _find_module_rate(file_rates, module)
        if module_percent is None:
            failures.append(f"module not found in coverage report: {module}")
            continue
        print(f"Module coverage: {module} => {module_percent:.2f}% (threshold {threshold:.2f}%)")
        if module_percent < threshold:
            failures.append(
                "module coverage "
                f"{module_percent:.2f}% is below threshold {threshold:.2f}% for {module}"
            )
    return failures


def _check_package_thresholds(
    file_lines: dict[str, tuple[int, int]],
    package_thresholds: dict[str, float],
) -> list[str]:
    service_dirs = {
        prefix[len("services/") :]
        for prefix in package_thresholds
        if prefix.startswith("services/")
    }
    failures: list[str] = []
    for prefix, threshold in sorted(package_thresholds.items()):
        matched = [
            counts
            for filename, counts in file_lines.items()
            if _class_belongs_to_package(filename, prefix, service_dirs)
        ]
        if not matched:
            failures.append(f"package not found in coverage report: {prefix}")
            continue
        covered = sum(item[0] for item in matched)
        total = sum(item[1] for item in matched)
        package_percent = (covered / total) * 100.0 if total > 0 else 0.0
        print(f"Package coverage: {prefix} => {package_percent:.2f}% (threshold {threshold:.2f}%)")
        if package_percent < threshold:
            failures.append(
                "package coverage "
                f"{package_percent:.2f}% is below threshold {threshold:.2f}% for {prefix}"
            )
    return failures


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Validate global, package, and selected module coverage thresholds from coverage.xml."
        )
    )
    parser.add_argument(
        "--coverage-file",
        default="coverage.xml",
        help="Path to Cobertura XML coverage report (default: coverage.xml).",
    )
    parser.add_argument(
        "--global-threshold",
        type=float,
        default=80.0,
        help="Minimum mixed (line+branch) coverage percentage.",
    )
    parser.add_argument(
        "--line-threshold",
        type=float,
        default=80.0,
        help="Minimum global line coverage percentage.",
    )
    parser.add_argument(
        "--branch-threshold",
        type=float,
        default=70.0,
        help="Minimum global branch coverage percentage.",
    )
    parser.add_argument(
        "--module-threshold",
        action="append",
        default=[],
        help="Per-module line-rate threshold in the form path=percent (repeatable).",
    )
    parser.add_argument(
        "--package-threshold",
        action="append",
        default=[],
        help="Per-package aggregated line-rate threshold in the form prefix=percent (repeatable).",
    )
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    module_thresholds = _parse_module_thresholds(args.module_threshold)
    package_thresholds = _parse_package_thresholds(args.package_threshold)
    root = ET.parse(args.coverage_file).getroot()

    failures = _check_global_thresholds(
        root,
        line_threshold=args.line_threshold,
        branch_threshold=args.branch_threshold,
        global_threshold=args.global_threshold,
    )
    file_rates, file_lines = _extract_class_metrics(root)
    failures.extend(_check_package_thresholds(file_lines, package_thresholds))
    failures.extend(_check_module_thresholds(file_rates, module_thresholds))

    if failures:
        print("Coverage threshold check failed:")
        for failure in failures:
            print(f"- {failure}")
        return 1

    print("Coverage threshold check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
