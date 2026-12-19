"""Profile-scoped env reads for vault configuration.

A cron fire bound to a profile keeps that profile's ``.env`` in the task's
secret scope and out of ``os.environ``, so reading ``os.environ`` directly
resolves the wrong identity there. A standalone CLI run has no Hermes
scope, so ``os.environ`` is the fallback.
"""

from __future__ import annotations

import os


def profile_env(name: str) -> str:
    """``name`` from the active secret scope, else ``os.environ`` (stripped)."""
    try:
        from agent.secret_scope import get_secret_str
    except ImportError:
        # standalone CLI: hermes-agent is not importable
        return os.environ.get(name, "").strip()
    return get_secret_str(name).strip()