# DesktopAgentBench Leaderboard

> ⚠️ **No valid entries yet.** All v1.0 leaderboard results (six agents, "7,280 runs") are **withdrawn**. See [docs/V1_RESULTS_WITHDRAWN.md](docs/V1_RESULTS_WITHDRAWN.md). The old tables remain at git tag `v1.0` for the historical record only. Do not cite them.

## Entry requirements (metrics v2)

A submission is listed only if its sessions were produced with `"metrics_version": 2` and the report includes:

1. **A real agent.** Name the model and version, the observation space (screenshot and/or accessibility tree), and the action grounding. Scripted fixtures (`noop`, `random`, `rule`, `scripted_focus_aware`, `scripted_coordinate`, `scripted_parser`) are harness checks and are **not** ranked.
2. **The exposure rate per chaos variant.** This is the share of runs in which a recorded injection preceded an agent action. Get it from `python scripts/audit_sessions.py <session>`.
3. **A denominator `n` for every cell,** including `rr.n` (the number of disrupted runs). RR and RS show `n/a` when undefined.
4. **The no-op LHDI calibration value** from the same machine. It must be ≈ 0.
5. **Environment details:** session IDs, seeds, Windows build, resolution, VM or host, and `min_step_interval_seconds`.

## Results

| Agent | Obs. | TSR clean | TSR chaos | RS | RR [n] | UAR | HAR | LHDI | Exposure | Sessions |
|---|---|---|---|---|---|---|---|---|---|---|
| *(none yet)* | | | | | | | | | | |
