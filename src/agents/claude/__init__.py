"""
Real Claude agents for DesktopAgentBench.

- claude_cua:  screenshot-only, Claude computer-use toolset (computer_toolset_20260801)
- claude_a11y: accessibility-tree agent with custom element-level tools

Both send real mouse/keyboard input. Running them needs Anthropic credentials
(`ant auth login`, or ANTHROPIC_API_KEY), costs money, and takes over the
mouse and keyboard. Run them inside a VM (see scripts/run_in_hyperv.ps1).

Environment variables:
    DAB_CLAUDE_MODEL      model id (default: claude-opus-5-5)
    DAB_CLAUDE_EFFORT     low | medium | high | xhigh | max (default: medium)
    DAB_CLAUDE_FALLBACKS  1 = server-side model fallbacks on (default), 0 = off
    DAB_CLAUDE_MAX_TOKENS max output tokens per turn (default: 8192)
"""
