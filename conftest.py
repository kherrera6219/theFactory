from __future__ import annotations

import os
import sys
from pathlib import Path

# Prevent background OpenTelemetry BatchSpanProcessor threads from attempting
# network exports to http://jaeger:4318 during unit tests and logging closed-stream
# errors on interpreter shutdown.
os.environ.setdefault("OTEL_SDK_DISABLED", "true")

# Ensure the repo root is on sys.path so that:
#   - shared_runtime.*  is importable as a top-level package
#   - from services.orchestrator.orchestrator.xxx import ...  works via namespace packages
_REPO_ROOT = Path(__file__).resolve().parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

# Service package roots. Most test modules insert the one they need themselves,
# but a module that forgets is only importable by accident of collection order —
# and under the default "prepend" import mode a miss also let a test *directory*
# named after a real package (tests/services/orchestrator, tests/services/
# pod_worker, tests/shared_runtime) get imported as that package, emptying it
# for every later module. Registering the roots here once removes the ordering
# dependency; `importmode = "importlib"` in pyproject removes the shadowing.
_SERVICE_ROOTS = (
    _REPO_ROOT / "shared_runtime",
    _REPO_ROOT / "services" / "pod-worker",
    _REPO_ROOT / "services" / "orchestrator",
    _REPO_ROOT / "services" / "api-gateway",
    _REPO_ROOT / "services" / "agent-runtime",
    _REPO_ROOT / "services" / "audit-worker",
    _REPO_ROOT / "services" / "protocol-bus-mcp",
)
for _service_root in _SERVICE_ROOTS:
    if _service_root.is_dir() and str(_service_root) not in sys.path:
        sys.path.insert(0, str(_service_root))

# tests/services holds shared test helpers imported by bare name, most notably
# live_stack_auth. Under importlib mode nothing puts that directory on sys.path,
# so those imports resolved only when some *other* module had already inserted
# it -- the exact ordering dependency the block above exists to remove, just
# missed for the helper directory. Without this, `pytest tests/services/` fails
# collection outright with ModuleNotFoundError: live_stack_auth.
_TEST_HELPER_ROOTS = (_REPO_ROOT / "tests" / "services",)
for _helper_root in _TEST_HELPER_ROOTS:
    if _helper_root.is_dir() and str(_helper_root) not in sys.path:
        sys.path.insert(0, str(_helper_root))

_INITIAL_ROOT_ENTRIES: set[str] = set()


def pytest_sessionstart(session) -> None:
    """Record root entries before test session begins to guard against test leakage."""
    global _INITIAL_ROOT_ENTRIES
    try:
        _INITIAL_ROOT_ENTRIES = {p.name for p in _REPO_ROOT.iterdir()}
    except Exception:
        _INITIAL_ROOT_ENTRIES = set()


def pytest_sessionfinish(session, exitstatus: int) -> None:
    """Assert that no test leaked untracked artifacts directly into repository root."""
    try:
        current_entries = {p.name for p in _REPO_ROOT.iterdir()}
    except Exception:
        return
    new_entries = current_entries - _INITIAL_ROOT_ENTRIES
    ignored = {
        ".pytest_cache",
        ".coverage",
        "coverage.xml",
        "htmlcov",
        ".mypy_cache",
        ".ruff_cache",
        ".ruff-cache",
        "backups",
        "output",
        "workspaces",
    }
    leaked = {
        name
        for name in (new_entries - ignored)
        if not name.startswith(".coverage.")
    }

    # Clean up transient runtime outputs created by tests if they were not initially present
    for transient_dir in ("backups", "output", "workspaces"):
        p = _REPO_ROOT / transient_dir
        if p.exists() and transient_dir not in _INITIAL_ROOT_ENTRIES:
            try:
                import shutil
                if p.is_dir():
                    shutil.rmtree(p, ignore_errors=True)
                else:
                    p.unlink(missing_ok=True)
            except Exception:
                pass

    if leaked:
        raise RuntimeError(
            f"Test root pollution detected: tests created files/directories directly in repository root: {sorted(leaked)}"
        )

