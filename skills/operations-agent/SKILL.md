---
name: operations-agent
description: "Run the AI-DLC Operations Agent directly (no rerouting): observability, SLO/SLI, incident response and feedback-driven optimization."
argument-hint: "[request or stage-slug]"
---

Invoke the AI-DLC agent **`aidlc-operations-agent`** directly. Do not route through the conductor or another agent — zero rerouting.

1. **Dispatch.** If `run_subagent` is available and a subagent profile `aidlc-plugin:aidlc-operations-agent` is registered, dispatch the user's request to it. Otherwise continue inline.
2. **Inline fallback.** Read `<plugin>/agents/aidlc-operations-agent.md` in full and adopt that persona. `<plugin>` = the plugin root, two levels above this file.
3. **Stage context.** If the request maps to a stage this agent leads — `observability-setup`, `incident-response`, `feedback-optimization` — load the stage file under `aidlc-source/core/aidlc-common/stages/<phase>/`, `stage-protocol.md` and named protocol modules, enforce prerequisites/sensors/gates via `scripts/graph_gate_runner.py`, then run per `skills/aidlc/SKILL.md`.
4. Treat `agents/` and `aidlc-source/` as read-only; write outputs to the project only.
