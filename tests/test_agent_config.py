"""Every agent named in stats/config.py must resolve to a runnable player."""

from __future__ import annotations

import pytest

from stats.agents import resolve_factory
from stats.config import ACTIVE_AGENTS, PARENTS, SKIP_REASONS


@pytest.mark.parametrize("agent", [a for a in ACTIVE_AGENTS if a not in SKIP_REASONS])
def test_active_agent_resolves(agent):
    factory, reason = resolve_factory(agent)
    assert factory is not None, reason


@pytest.mark.parametrize(
    "agent", sorted({c for c in PARENTS} | {p for ps in PARENTS.values() for p in ps})
)
def test_parent_table_agent_resolves(agent):
    factory, reason = resolve_factory(agent)
    assert factory is not None, reason
