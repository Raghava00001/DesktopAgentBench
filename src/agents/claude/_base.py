"""
Shared machinery for the Claude agents: API calls, tool-call queueing, and
mapping one model turn (possibly several tool calls) onto the harness's
one-action-per-step loop.

Loop contract with the orchestrator (one harness step == one tool call):
    decide()          -> if tool calls are queued from the last model turn, pop one;
                         otherwise send the accumulated tool results (plus a fresh
                         observation) and ask the model for its next turn.
    execute_action()  -> perform the popped tool call on the desktop and store its
                         tool_result. If it fails, every remaining queued call of
                         that turn is answered "Not executed" and dropped.
A model turn with no tool calls ends the run ("done"); a turn containing the
NEED_HUMAN marker ends it as "ask_human" (counted by HAR).
"""

from __future__ import annotations

import logging
import os
from abc import abstractmethod
from collections import deque
from dataclasses import dataclass, field
from typing import Any

from PIL import Image

from src.agents.adapter import Action, AgentAdapter

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = "medium"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
NEED_HUMAN_MARKER = "[[NEED_HUMAN]]"
NOT_EXECUTED = "Not executed: an earlier computer action in this turn failed."
INVALID_INPUT = "invalid_input"  # action type for a tool call whose input could not be parsed


@dataclass
class PendingCall:
    """One tool_use block from the model, waiting to be executed."""
    block: Any                      # the SDK ToolUseBlock (or a test double)
    action: Action                  # harness-level Action logged for metrics
    result: dict[str, Any] | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def _block_get(block: Any, key: str, default: Any = None) -> Any:
    if isinstance(block, dict):
        return block.get(key, default)
    return getattr(block, key, default)


class ClaudeAgentBase(AgentAdapter):
    """Base class: subclasses define tools, prompts, and how to run one tool call."""

    VERSION = "2.0.0"

    def __init__(self, client: Any | None = None, io: Any | None = None) -> None:
        self._client = client
        self._io = io
        self.model = os.environ.get("DAB_CLAUDE_MODEL", DEFAULT_MODEL)
        self.effort = os.environ.get("DAB_CLAUDE_EFFORT", DEFAULT_EFFORT)
        self.use_fallbacks = os.environ.get("DAB_CLAUDE_FALLBACKS", "1") != "0"
        self.max_tokens = int(os.environ.get("DAB_CLAUDE_MAX_TOKENS", "8192"))
        self._reset()

    # ------------------------------------------------------------------ state

    def _reset(self) -> None:
        self._messages: list[dict[str, Any]] = []
        self._queue: deque[PendingCall] = deque()
        self._finished: list[PendingCall] = []   # executed (or skipped) this turn
        self._current: PendingCall | None = None
        self._done = False
        self._instruction = ""
        self._app_info: dict[str, Any] = {}
        self._api_calls = 0
        self._usage = {"input_tokens": 0, "output_tokens": 0,
                       "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
        self._last_stop_reason: str | None = None
        self._last_model: str | None = None

    def version(self) -> str:
        return self.VERSION

    def get_metadata(self) -> dict[str, Any]:
        meta = super().get_metadata()
        meta.update({"model": self.model, "effort": self.effort,
                     "server_side_fallbacks": self.use_fallbacks})
        return meta

    def setup(self, task_instruction: str, app_info: dict[str, Any]) -> None:
        self._reset()
        self._instruction = task_instruction
        self._app_info = dict(app_info or {})
        if self._io is None:
            from src.platform.desktop_io import DesktopIO
            self._io = DesktopIO()
        if self._client is None:
            import anthropic
            self._client = anthropic.Anthropic()  # ant auth login, or ANTHROPIC_API_KEY

    def get_state(self) -> dict[str, Any]:
        return {
            "api_calls": self._api_calls,
            "queued_tool_calls": len(self._queue),
            "usage": dict(self._usage),
            "stop_reason": self._last_stop_reason,
            "served_model": self._last_model,
        }

    def signals_done(self) -> bool:
        return self._done

    def teardown(self) -> None:
        self._queue.clear()
        self._current = None

    # --------------------------------------------------------- subclass hooks

    @abstractmethod
    def _system_prompt(self) -> str: ...

    @abstractmethod
    def _tools(self) -> list[dict[str, Any]]: ...

    @abstractmethod
    def _observation_blocks(self, screenshot: Image.Image,
                            a11y_tree: dict[str, Any] | None) -> list[dict[str, Any]]:
        """Content blocks describing the current screen (first turn and after results)."""

    @abstractmethod
    def _accepts(self, block: Any) -> bool:
        """True if this tool_use block belongs to this agent's tools."""

    @abstractmethod
    def _to_action(self, block: Any) -> Action:
        """Map a tool_use block to the harness Action that is logged for metrics."""

    @abstractmethod
    def _run_call(self, call: PendingCall) -> dict[str, Any]:
        """Execute a call on the desktop; return its tool_result block. Raise on failure."""

    def _error_result(self, call: PendingCall, message: str) -> dict[str, Any]:
        return {"type": "tool_result", "tool_use_id": _block_get(call.block, "id"),
                "is_error": True, "content": message}

    # ------------------------------------------------------------------- loop

    def decide(self, screenshot: Image.Image, accessibility_tree: dict[str, Any] | None,
               task_instruction: str) -> Action:
        if self._done:
            return Action("done", reasoning="already finished")
        if not self._queue:
            action = self._next_model_turn(screenshot, accessibility_tree)
            if action is not None:
                return action
        self._current = self._queue.popleft()
        return self._current.action

    def execute_action(self, action: Action) -> bool:
        call = self._current
        self._current = None
        if call is None:
            # done / ask_human / observe actions created without a tool call
            return action.action_type in ("done", "ask_human", "noop")
        try:
            if call.action.action_type == INVALID_INPUT:
                call.result = self._error_result(
                    call, f"Invalid tool input: {call.action.parameters.get('error')}")
            else:
                call.result = self._run_call(call)
            ok = not call.result.get("is_error", False)
        except Exception as e:
            logger.warning(f"{self.name()}: action {action.action_type} failed: {e}")
            call.result = self._error_result(call, f"Action failed: {e}")
            ok = False
        self._finished.append(call)
        if not ok:
            while self._queue:
                skipped = self._queue.popleft()
                skipped.result = self._error_result(skipped, NOT_EXECUTED)
                self._finished.append(skipped)
        return ok

    def _next_model_turn(self, screenshot: Image.Image,
                         a11y_tree: dict[str, Any] | None) -> Action | None:
        """Send results/observation, call the model, queue its tool calls."""
        if not self._messages:
            content = [{"type": "text", "text": self._first_user_text()}]
            content += self._observation_blocks(screenshot, a11y_tree)
        else:
            content = [c.result for c in self._finished if c.result is not None]
            content += self._followup_blocks(screenshot, a11y_tree)
        self._finished = []
        self._messages.append({"role": "user", "content": content})

        try:
            response = self._create()
        except Exception as e:
            logger.error(f"{self.name()}: API call failed: {e}")
            self._done = True
            return Action("error", {"error": type(e).__name__}, reasoning=str(e)[:500])

        self._api_calls += 1
        self._record_usage(response)
        self._messages.append({"role": "assistant", "content": response.content})
        self._last_stop_reason = response.stop_reason

        text = "\n".join(_block_get(b, "text", "") for b in response.content
                         if _block_get(b, "type") == "text").strip()
        calls = [b for b in response.content
                 if _block_get(b, "type") == "tool_use" and self._accepts(b)]

        if response.stop_reason == "refusal":
            self._done = True
            return Action("done", {"stop_reason": "refusal"}, reasoning=text[:1000] or "refusal")
        if NEED_HUMAN_MARKER in text:
            self._done = True
            return Action("ask_human", {}, reasoning=text[:1000])
        if not calls:
            self._done = True
            return Action("done", {"stop_reason": response.stop_reason}, reasoning=text[:1000])

        for i, block in enumerate(calls):
            try:
                action = self._to_action(block)
            except Exception as e:
                # Malformed tool input: answer it with an error result (every
                # tool_use needs one) so the model can correct itself, instead
                # of letting the exception end the run.
                action = Action(INVALID_INPUT, {"tool": _block_get(block, "name"),
                                                "error": str(e)[:200]})
            if i == 0 and text:
                action.reasoning = text[:1000]
            self._queue.append(PendingCall(block=block, action=action))
        return None

    def _first_user_text(self) -> str:
        return (f"Task: {self._instruction}\n"
                f"Target application: {self._app_info.get('app', 'unknown')}\n"
                "When the task is complete, reply with a short summary and no tool calls. "
                f"If you cannot continue without a human, include {NEED_HUMAN_MARKER} "
                "and explain why.")

    def _followup_blocks(self, screenshot: Image.Image,
                         a11y_tree: dict[str, Any] | None) -> list[dict[str, Any]]:
        return []

    def _create(self) -> Any:
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_tokens,
            "system": [{"type": "text", "text": self._system_prompt(),
                        "cache_control": {"type": "ephemeral"}}],
            "tools": self._tools(),
            "messages": self._messages,
            "output_config": {"effort": self.effort},
        }
        if self.use_fallbacks:
            return self._client.beta.messages.create(
                betas=[FALLBACK_BETA], fallbacks="default", **kwargs)
        return self._client.messages.create(**kwargs)

    def _record_usage(self, response: Any) -> None:
        usage = _block_get(response, "usage")
        for k in self._usage:
            v = _block_get(usage, k, 0) if usage is not None else 0
            self._usage[k] += int(v or 0)
        self._last_model = _block_get(response, "model")
