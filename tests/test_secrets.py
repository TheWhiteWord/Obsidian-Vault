"""profile_env: the bound secret scope wins; os.environ is the fallback.

A cron fire bound to a profile keeps its .env in the task's secret scope and
out of os.environ — the old direct os.environ reads resolved the wrong agent
there (issue: cron tool-context agent identity).
"""
import sys
import types

from vault.paths import resolve_vault_root
from vault.secrets import profile_env

VAR = "OBSIDIAN_VAULT_PATH"


def _fake_scope(monkeypatch, value):
    """Install a stand-in agent.secret_scope returning *value* for *VAR*."""
    mod = types.ModuleType("agent.secret_scope")
    mod.get_secret_str = lambda name, default="": value if name == VAR else default
    pkg = types.ModuleType("agent")
    pkg.secret_scope = mod
    monkeypatch.setitem(sys.modules, "agent", pkg)
    monkeypatch.setitem(sys.modules, "agent.secret_scope", mod)


def test_scope_beats_environ(monkeypatch):
    _fake_scope(monkeypatch, "/scoped/vault")
    monkeypatch.setenv(VAR, "/env/vault")
    assert profile_env(VAR) == "/scoped/vault"


def test_environ_when_scope_unavailable(monkeypatch):
    # A scope module without get_secret_str: the from-import raises
    # ImportError and the standalone-CLI fallback takes over.
    monkeypatch.setitem(sys.modules, "agent", types.ModuleType("agent"))
    monkeypatch.setitem(sys.modules, "agent.secret_scope",
                        types.ModuleType("agent.secret_scope"))
    monkeypatch.setenv(VAR, "/env/vault")
    assert profile_env(VAR) == "/env/vault"


def test_resolve_vault_root_reads_scope(monkeypatch, tmp_path):
    # The cron regression: the path lives only in the bound scope.
    _fake_scope(monkeypatch, str(tmp_path))
    monkeypatch.delenv(VAR, raising=False)
    assert resolve_vault_root() == tmp_path