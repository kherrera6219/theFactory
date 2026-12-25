"""Shared FastAPI auth dependencies for orchestrator route modules.

Defined here (not in ``orchestrator.main``) so route modules can be imported
cold without triggering a circular import back to ``orchestrator.main``.
``orchestrator.main`` re-exports these exact objects so ``dependency_overrides``
keyed by ``orchestrator.main.INTERNAL_AUTH`` / ``MUTATION_AUTH`` / ``READ_AUTH``
retain identical object identity.
"""

from __future__ import annotations

from fastapi import Depends

from ..auth import require_roles
from ..settings import load_settings

SETTINGS = load_settings()
MUTATION_AUTH = require_roles(SETTINGS, {"mutate", "admin", "worker"})
INTERNAL_AUTH = require_roles(SETTINGS, {"internal", "admin", "worker"})
READ_AUTH = require_roles(SETTINGS, {"read", "mutate", "admin", "worker", "internal"})

MUTATION_AUTH_DEP = Depends(MUTATION_AUTH)
INTERNAL_AUTH_DEP = Depends(INTERNAL_AUTH)
READ_AUTH_DEP = Depends(READ_AUTH)

__all__ = [
    "SETTINGS",
    "MUTATION_AUTH",
    "INTERNAL_AUTH",
    "READ_AUTH",
    "MUTATION_AUTH_DEP",
    "INTERNAL_AUTH_DEP",
    "READ_AUTH_DEP",
]
