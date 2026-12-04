"""Scripted fixtures get their context explicitly and are flagged as fixtures."""

from __future__ import annotations

import pytest

from src.agents.registry import get_agent_registry

FIXTURES = ["scripted_focus_aware", "scripted_coordinate", "scripted_parser"]


@pytest.mark.parametrize("name", FIXTURES)
def test_fixture_registered_and_flagged(name):
    reg = get_agent_registry()
    reg.discover_builtins()
    cls = reg.get(name)
    assert cls is not None
    agent = cls()
    assert agent.name() == name
    assert getattr(agent, "is_scripted_fixture", False) is True
    assert agent.get_metadata()["scripted_fixture"] is True


@pytest.mark.parametrize("name", FIXTURES)
def test_fixture_uses_explicit_context(name):
    reg = get_agent_registry()
    reg.discover_builtins()
    agent = reg.get(name)()
    agent.set_fixture_context("calc_001", "clean")
    agent.setup("Compute 2+2", {"app": "calc"})
    assert agent._task_id == "calc_001"
    assert agent._variant_name == "clean"


def test_coordinate_fixture_repeats_clicks_under_delay():
    reg = get_agent_registry()
    reg.discover_builtins()
    agent = reg.get("scripted_coordinate")()
    agent.set_fixture_context("calc_001", "delay")
    agent.setup("x", {"app": "calc"})
    clicks = [a for a in agent._simulated_actions if a.action_type == "click"]
    assert len(clicks) >= 3


def test_real_agents_do_not_get_fixture_hook():
    from src.agents.builtin.noop_agent import NoopAgent
    assert not getattr(NoopAgent(), "is_scripted_fixture", False)
