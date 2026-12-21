#!/usr/bin/env python3
"""Management CLI for governed Knowledge Lake pack publication (Build Step 2)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
ORCH_ROOT = REPO_ROOT / "services" / "orchestrator"
if str(ORCH_ROOT) not in sys.path:
    sys.path.insert(0, str(ORCH_ROOT))

from orchestrator.knowledge_pack_service import (  # noqa: E402
    KnowledgePackService,
    PostgresKnowledgePackStore,
)
from orchestrator.settings import load_settings  # noqa: E402
from orchestrator.storage_core import close_connection_pool, init_connection_pool  # noqa: E402


def _make_service() -> tuple[KnowledgePackService, bool]:
    settings = load_settings()
    init_connection_pool(settings)
    service = KnowledgePackService(
        PostgresKnowledgePackStore(),
        catalog_dir=settings.knowledge_packs_dir,
        vector_stores_enabled={
            "qdrant": settings.qdrant_enabled,
            "milvus": settings.milvus_enabled,
            "neo4j": settings.neo4j_enabled,
        },
    )
    return service, True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage Knowledge Lake pack lifecycle.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_prev = sub.add_parser("preview", help="Preview a registered pack against active DB state.")
    p_prev.add_argument("pack_name")
    p_prev.add_argument("--scope", default="organization")
    p_prev.add_argument("--owner", default="default")

    p_stage = sub.add_parser("stage", help="Stage a validated pack revision.")
    p_stage.add_argument("pack_name")
    p_stage.add_argument("--scope", default="organization")
    p_stage.add_argument("--owner", default="default")
    p_stage.add_argument("--operator", default="operator")
    p_stage.add_argument("--idempotency-key", required=True)
    p_stage.add_argument("--expected-digest", default=None)
    p_stage.add_argument("--expected-generation", type=int, default=0)

    p_app = sub.add_parser("approve", help="Approve an exact staged candidate digest.")
    p_app.add_argument("--import-id", required=True)
    p_app.add_argument("--approver", default="operator")
    p_app.add_argument("--expected-digest", required=True)

    p_pub = sub.add_parser("publish", help="Publish an approved pack revision.")
    p_pub.add_argument("--import-id", required=True)
    p_pub.add_argument("--publisher", default="operator")
    p_pub.add_argument("--expected-generation", type=int, required=True)
    p_pub.add_argument("--expected-digest", required=True)
    p_pub.add_argument("--policy", default="local_first")

    p_q = sub.add_parser("query", help="Query published or staged review packs.")
    p_q.add_argument("query")
    p_q.add_argument("--scope", default="organization")
    p_q.add_argument("--owner", default="default")
    p_q.add_argument("--language", default="general")
    p_q.add_argument("--agent", default=None)
    p_q.add_argument("--top-k", type=int, default=5)
    p_q.add_argument("--snapshot-id", default=None)
    p_q.add_argument("--review-import-id", default=None)

    p_rb = sub.add_parser("rollback", help="Roll back pack active pointer to a prior revision.")
    p_rb.add_argument("--pack-key", required=True)
    p_rb.add_argument("--target-revision-id", required=True)
    p_rb.add_argument("--expected-generation", type=int, required=True)
    p_rb.add_argument("--operator", default="operator")
    p_rb.add_argument("--reason", required=True)

    p_rev = sub.add_parser("revoke", help="Revoke a document version or revision immediately.")
    p_rev.add_argument("--pack-key", required=True)
    p_rev.add_argument("--doc-version-id", default=None)
    p_rev.add_argument("--revision-id", default=None)
    p_rev.add_argument("--operator", default="operator")
    p_rev.add_argument("--reason", required=True)

    p_st = sub.add_parser("status", help="List registered packs and pending jobs.")
    p_st.add_argument("--revision-id", default=None)

    p_jobs = sub.add_parser("process-jobs", help="Process queued/retryable mirror jobs.")
    p_jobs.add_argument("--revision-id", default=None)
    p_jobs.add_argument("--limit", type=int, default=50)

    args = parser.parse_args(argv)
    service, pool_opened = _make_service()
    try:
        if args.command == "preview":
            result = service.preview(args.pack_name, scope=args.scope, owner=args.owner)
        elif args.command == "stage":
            result = service.stage(
                args.pack_name,
                scope=args.scope,
                owner=args.owner,
                operator_id=args.operator,
                idempotency_key=args.idempotency_key,
                expected_digest=args.expected_digest,
                expected_generation=args.expected_generation,
            )
        elif args.command == "approve":
            result = service.approve(
                import_id=args.import_id,
                approver_id=args.approver,
                expected_digest=args.expected_digest,
            )
        elif args.command == "publish":
            result = service.publish(
                import_id=args.import_id,
                publisher_id=args.publisher,
                expected_generation=args.expected_generation,
                expected_digest=args.expected_digest,
                policy=args.policy,
            )
        elif args.command == "query":
            result = service.query(
                args.query,
                scope=args.scope,
                owner=args.owner,
                language=args.language,
                agent_id=args.agent,
                top_k=args.top_k,
                snapshot_id=args.snapshot_id,
                review_import_id=args.review_import_id,
            )
        elif args.command == "rollback":
            result = service.rollback(
                pack_key=args.pack_key,
                target_revision_id=args.target_revision_id,
                expected_generation=args.expected_generation,
                operator_id=args.operator,
                reason=args.reason,
            )
        elif args.command == "revoke":
            result = service.revoke(
                pack_key=args.pack_key,
                doc_version_id=args.doc_version_id,
                revision_id=args.revision_id,
                operator_id=args.operator,
                reason=args.reason,
            )
        elif args.command == "process-jobs":
            from orchestrator.knowledge_pack_worker import process_pending_jobs

            settings = load_settings()
            result = process_pending_jobs(
                service.store,
                settings=settings,
                revision_id=args.revision_id,
                limit=args.limit,
            )
        else:
            result = {
                "packs": service.list_packs(),
                "queued_jobs": service.store.list_jobs(
                    revision_id=args.revision_id, state="queued"
                ),
            }
        print(json.dumps(result, indent=2, default=str))
        return 0
    finally:
        if pool_opened:
            close_connection_pool()


if __name__ == "__main__":
    raise SystemExit(main())
