#!/usr/bin/env python3
"""Offline CLI previewer for Knowledge Lake packs (Build Step 1).

Performs zero database writes, zero outbound HTTP requests, and zero paid calls.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ORCH_ROOT = REPO_ROOT / "services" / "orchestrator"
if str(ORCH_ROOT) not in sys.path:
    sys.path.insert(0, str(ORCH_ROOT))

from orchestrator.knowledge_pack_importer import (  # noqa: E402
    evaluate_acceptance_queries,
    preview_lexical_query,
    preview_pack,
    strip_document_bodies,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Preview and validate a local Knowledge Lake pack offline."
    )
    parser.add_argument(
        "--pack",
        default="knowledge/packs/phase-01",
        help="Path to the Knowledge Lake pack directory (default: knowledge/packs/phase-01).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON output.",
    )
    parser.add_argument(
        "--query",
        default="",
        help="Optional lexical preview query to rank against the pack.",
    )
    parser.add_argument(
        "--agent",
        default="",
        help="Optional agent ID or two-digit number hint for lexical ranking.",
    )
    parser.add_argument(
        "--top-k",
        type=int,
        default=5,
        help="Number of ranked results to display for --query (default: 5).",
    )
    parser.add_argument(
        "--check-acceptance",
        default="",
        help="Path to an acceptance JSON file (e.g. knowledge/ingestion-acceptance.json).",
    )
    args = parser.parse_args(argv)

    report = preview_pack(args.pack)
    payload: dict[str, object] = strip_document_bodies(report)
    exit_code = 0 if report["valid"] else 1

    if args.query:
        payload["query_results"] = preview_lexical_query(
            report,
            args.query,
            agent_id=args.agent or None,
            top_k=args.top_k,
        )

    acceptance_result = None
    if args.check_acceptance:
        acceptance_result = evaluate_acceptance_queries(report, args.check_acceptance)
        payload["acceptance"] = acceptance_result
        if not acceptance_result["all_passed"]:
            exit_code = 1

    if args.json:
        print(json.dumps(payload, indent=2, sort_keys=False))
        return exit_code

    print(f"Pack: {report['pack_id']} (version={report['version'] or 'unknown'})")
    print(f"Valid: {report['valid']}  Status: {report['release_status']}  Approved: {report['approved']}")
    print(
        f"Eligible: {report['eligible_count']} docs ({report['total_raw_bytes']} bytes)  "
        f"Excluded unlisted: {len(report['excluded_unlisted_files'])} {report['excluded_unlisted_files']}"
    )
    print(
        f"Digest: {report['candidate_digest'] or 'none'}  "
        f"Outbound calls: {report['outbound_calls']}  DB writes: {report['db_writes']}  "
        f"Est. cost: ${report['estimated_embedding_cost_usd']:.2f}"
    )
    if report["validation_errors"]:
        print("Validation errors:")
        for err in report["validation_errors"]:
            loc = err.get("path") or err.get("entry_id") or "-"
            print(f"  - [{err['code']}] ({loc}): {err['message']}")

    if args.query:
        print(f"Query results ({args.query!r}):")
        for idx, hit in enumerate(payload.get("query_results", []), 1):  # type: ignore[arg-type]
            print(f"  {idx}. {hit['id']} (score={hit['score']}) — {hit['title']}")

    if acceptance_result is not None:
        print(
            f"Acceptance ranking: {acceptance_result['passed']}/{acceptance_result['total']} passed"
        )
        for item in acceptance_result["results"]:
            mark = "PASS" if item["passed"] else "FAIL"
            print(
                f"  [{mark}] expected={item['expected_id']} top_k={item['top_k']} "
                f"rank={item['rank']} agent={item['agent']} returned={item['returned_ids']}"
            )

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
