"""Verify SHA-256 hash-chain integrity across ``agent_action_events``.

Usage:
    python scripts/verify_audit_chain.py [--project-id <id>]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
ORCH_ROOT = REPO_ROOT / "services" / "orchestrator"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(ORCH_ROOT) not in sys.path:
    sys.path.insert(0, str(ORCH_ROOT))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Verify tamper-evident SHA-256 audit chain integrity."
    )
    parser.add_argument(
        "--project-id",
        default=None,
        help="Optional project_id to restrict verification to.",
    )
    args = parser.parse_args(argv)

    from orchestrator import audit_events, storage_core
    from orchestrator.settings import load_settings

    settings = load_settings()
    storage_core.init_connection_pool(settings)
    try:
        result = audit_events.verify_audit_chain(settings, project_id=args.project_id)
    finally:
        storage_core.close_connection_pool()

    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result.get("valid") else 1


if __name__ == "__main__":
    raise SystemExit(main())
