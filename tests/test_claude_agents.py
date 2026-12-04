"""Claude agents against a fake API client and fake desktop I/O (no network, no input)."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from PIL import Image

import src.agents.claude.a11y_agent as a11y_mod
import src.agents.claude.computer_use as cua_mod
from src.agents.claude._base import FALLBACK_BETA, NEED_HUMAN_MARKER, NOT_EXECUTED
from src.agents.claude.a11y_agent import ClaudeA11yAgent
from src.agents.claude.computer_use import ClaudeComputerUseAgent, fit_scale


def tool_use(id_, name, inp, toolset="computer"):
    return NS(type="tool_use", id=id_, name=name, input=inp, toolset_name=toolset)


def text(t):
    return NS(type="text", text=t)


def response(*blocks, stop="tool_use"):
    return NS(content=list(blocks), stop_reason=stop, model="claude-opus-5-5",
              usage=NS(input_tokens=10, output_tokens=5, cache_read_input_tokens=0,
                       cache_creation_input_tokens=0))


class FakeClient:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls: list[dict] = []
        self.messages = NS(create=self._create)
        self.beta = NS(messages=NS(create=self._create))

    def _create(self, **kwargs):
        # snapshot the messages list as sent
        self.calls.append({**kwargs, "messages": [dict(m) for m in kwargs["messages"]]})
        return self._responses.pop(0)


class FakeIO:
    def __init__(self, size=(1920, 1080), fail_on=None):
        self.size = size
        self.log: list[tuple] = []
        self.fail_on = fail_on

    def capture(self):
        return Image.new("RGB", self.size, (30, 30, 30))

    def cursor_position(self):
        return (960, 540)

    def _rec(self, *ev):
        if self.fail_on and ev[0] == self.fail_on:
            raise RuntimeError("boom")
        self.log.append(ev)

    def click(self, x, y, button="left", clicks=1, modifiers=None):
        self._rec("click", x, y, button, clicks, tuple(modifiers or ()))

    def move(self, x, y): self._rec("move", x, y)
    def mouse_down(self): self._rec("down")
    def mouse_up(self): self._rec("up")
    def drag(self, *a, **k): self._rec("drag", *a)
    def scroll(self, x, y, d, n, modifiers=None): self._rec("scroll", x, y, d, n)
    def type_text(self, t): self._rec("type", t)
    def key(self, combo, repeat=1): self._rec("key", combo, repeat)
    def hold_key(self, combo, d): self._rec("hold", combo, d)


@pytest.fixture(autouse=True)
def no_settle(monkeypatch):
    monkeypatch.setattr(cua_mod, "SETTLE_SECONDS", 0.0)
    monkeypatch.setattr(a11y_mod, "SETTLE_SECONDS", 0.0)


def run_loop(agent, max_steps=20, tree=None):
    shot = Image.new("RGB", (1920, 1080))
    actions = []
    for _ in range(max_steps):
        a = agent.decide(shot, tree, "task")
        ok = agent.execute_action(a)
        actions.append((a, ok))
        if agent.signals_done():
            break
    return actions


def test_fit_scale():
    assert fit_scale(1920, 1080) == pytest.approx(2 / 3)
    assert fit_scale(1024, 768) == 1.0
    assert fit_scale(2560, 1600) == pytest.approx(0.5)


def test_cua_full_turn_maps_actions_and_scales_coordinates():
    client = FakeClient([
        response(text("Opening the menu."),
                 tool_use("t1", "left_click", {"coordinate": [640, 360]}),
                 tool_use("t2", "type", {"text": "hello"}),
                 tool_use("t3", "key", {"text": "ctrl+s"})),
        response(tool_use("t4", "screenshot", {})),
        response(text("Saved the file."), stop="end_turn"),
    ])
    io = FakeIO()
    agent = ClaudeComputerUseAgent(client=client, io=io)
    agent.setup("Save a file", {"app": "notepad"})
    actions = run_loop(agent)

    kinds = [a.action_type for a, _ in actions]
    assert kinds == ["click", "type", "hotkey", "observe", "done"]
    assert actions[0][0].parameters["x"] == 960 and actions[0][0].parameters["y"] == 540
    assert actions[0][0].reasoning == "Opening the menu."
    assert actions[2][0].parameters["keys"] == ["ctrl", "s"]
    assert io.log == [("click", 960, 540, "left", 1, ()), ("type", "hello"), ("key", "ctrl+s", 1)]
    assert agent.signals_done()

    # Request shape: toolset, effort, fallbacks on the beta endpoint
    first = client.calls[0]
    assert first["tools"] == [{"type": "computer_toolset_20260801"}]
    assert first["output_config"] == {"effort": "medium"}
    assert first["betas"] == [FALLBACK_BETA] and first["fallbacks"] == "default"
    assert first["model"] == "claude-opus-5-5"
    assert first["messages"][0]["content"][1]["type"] == "image"

    # Second call carries one tool_result per tool_use, with toolset_name, in order
    results = client.calls[1]["messages"][-1]["content"]
    assert [r["tool_use_id"] for r in results] == ["t1", "t2", "t3"]
    assert all(r["toolset_name"] == "computer" and r["content"] == "OK" for r in results)
    # Assistant content is passed back unchanged
    assert client.calls[1]["messages"][1]["role"] == "assistant"

    # Screenshot result carries an image scaled to 1280x720
    shot_result = client.calls[2]["messages"][-1]["content"][0]
    assert shot_result["tool_use_id"] == "t4" and shot_result["content"][0]["type"] == "image"


def test_cua_failure_marks_rest_of_turn_not_executed():
    client = FakeClient([
        response(tool_use("t1", "left_click", {"coordinate": [10, 10]}),
                 tool_use("t2", "type", {"text": "x"}),
                 tool_use("t3", "key", {"text": "Return"})),
        response(text("done"), stop="end_turn"),
    ])
    agent = ClaudeComputerUseAgent(client=client, io=FakeIO(fail_on="click"))
    agent.setup("t", {})
    actions = run_loop(agent)
    assert [(a.action_type, ok) for a, ok in actions] == [("click", False), ("done", True)]
    results = client.calls[1]["messages"][-1]["content"]
    assert [r["tool_use_id"] for r in results] == ["t1", "t2", "t3"]
    assert all(r["is_error"] and r["toolset_name"] == "computer" for r in results)
    assert results[1]["content"] == NOT_EXECUTED and results[2]["content"] == NOT_EXECUTED


def test_cua_need_human_marker_becomes_ask_human():
    client = FakeClient([response(text(f"A UAC prompt needs a password. {NEED_HUMAN_MARKER}"),
                                  stop="end_turn")])
    agent = ClaudeComputerUseAgent(client=client, io=FakeIO())
    agent.setup("t", {})
    actions = run_loop(agent)
    assert [a.action_type for a, _ in actions] == ["ask_human"]
    assert agent.signals_done()


def test_cua_refusal_and_api_error_end_run():
    agent = ClaudeComputerUseAgent(client=FakeClient([response(text("no"), stop="refusal")]),
                                   io=FakeIO())
    agent.setup("t", {})
    assert run_loop(agent)[0][0].parameters["stop_reason"] == "refusal"

    class Boom(FakeClient):
        def _create(self, **kw):
            raise RuntimeError("overloaded")

    agent = ClaudeComputerUseAgent(client=Boom([]), io=FakeIO())
    agent.setup("t", {})
    a, ok = run_loop(agent)[0]
    assert a.action_type == "error" and not ok and agent.signals_done()


def test_cua_fallbacks_can_be_disabled(monkeypatch):
    monkeypatch.setenv("DAB_CLAUDE_FALLBACKS", "0")
    monkeypatch.setenv("DAB_CLAUDE_EFFORT", "high")
    client = FakeClient([response(text("ok"), stop="end_turn")])
    agent = ClaudeComputerUseAgent(client=client, io=FakeIO())
    agent.setup("t", {})
    run_loop(agent)
    assert "betas" not in client.calls[0] and "fallbacks" not in client.calls[0]
    assert client.calls[0]["output_config"] == {"effort": "high"}


def test_cua_repeated_clicks_produce_identical_actions_for_uar():
    same = lambda i: response(tool_use(f"t{i}", "left_click", {"coordinate": [100, 100]}))  # noqa: E731
    client = FakeClient([same(1), same(2), same(3), response(text("x"), stop="end_turn")])
    agent = ClaudeComputerUseAgent(client=client, io=FakeIO())
    agent.setup("t", {})
    clicks = [a for a, _ in run_loop(agent) if a.action_type == "click"]
    assert len(clicks) == 3 and len({repr(sorted(c.parameters.items())) for c in clicks}) == 1


TREE = {"window_title": "Untitled - Notepad", "elements": [
    {"id": 0, "name": "Untitled - Notepad", "control_type": "Window", "rect": [0, 0, 800, 600],
     "enabled": True, "depth": 0},
    {"id": 1, "name": "Text editor", "control_type": "Document", "rect": [10, 50, 790, 590],
     "enabled": True, "depth": 1},
]}


def test_a11y_agent_clicks_element_centre_and_resends_tree():
    client = FakeClient([
        response(tool_use("a1", "click_element", {"element_id": 1, "button": "left",
                                                  "double": False}, toolset=None),
                 tool_use("a2", "type_text", {"text": "hi"}, toolset=None)),
        response(tool_use("a3", "click_element", {"element_id": 99, "button": "left",
                                                  "double": False}, toolset=None)),
        response(text("done"), stop="end_turn"),
    ])
    io = FakeIO()
    agent = ClaudeA11yAgent(client=client, io=io)
    assert agent.supports_accessibility_tree()
    agent.setup("type hi", {"app": "notepad"})
    actions = run_loop(agent, tree=TREE)
    assert [(a.action_type, ok) for a, ok in actions] == [
        ("click", True), ("type", True), ("click", False), ("done", True)]
    assert io.log[0] == ("click", 400, 320, "left", 1, ())

    tools = client.calls[0]["tools"]
    assert all(t["strict"] and t["input_schema"]["additionalProperties"] is False for t in tools)
    assert "[1] Document \"Text editor\"" in client.calls[0]["messages"][0]["content"][1]["text"]

    # tool results first, then a fresh tree text block; no toolset_name for custom tools
    second = client.calls[1]["messages"][-1]["content"]
    assert [b["type"] for b in second] == ["tool_result", "tool_result", "text"]
    assert "toolset_name" not in second[0]
    third = client.calls[2]["messages"][-1]["content"]
    assert third[0]["is_error"] and "No element with id 99" in third[0]["content"]


def test_registry_exposes_claude_agents():
    from src.agents.registry import get_agent_registry
    reg = get_agent_registry()
    reg.discover_builtins()
    assert reg.get("claude_cua") is ClaudeComputerUseAgent
    assert reg.get("claude_a11y") is ClaudeA11yAgent
