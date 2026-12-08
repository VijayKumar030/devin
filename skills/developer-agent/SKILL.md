---
name: developer-agent
description: "Run the AI-DLC Developer Agent directly (no rerouting): reverse engineering, code generation, API design, data modelling and code analysis."
argument-hint: "[request or stage-slug]"
---

Invoke the AI-DLC agent **`aidlc-developer-agent`** directly. Do not route through the conductor or another agent — zero rerouting.

1. **Dispatch.** If `run_subagent` is available and a subagent profile `aidlc-plugin:aidlc-developer-agent` is registered, dispatch the user's request to it. Otherwise continue inline.
2. **Inline fallback.** Read `<plugin>/agents/aidlc-developer-agent.md` in full and adopt that persona. `<plugin>` = the plugin root, two levels above this file.
3. **Stage context.** If the request maps to a stage this agent leads — `reverse-engineering`, `code-generation` — load the stage file under `aidlc-source/core/aidlc-common/stages/<phase>/`, `stage-protocol.md` and named protocol modules (`stage-protocol-construction.md` for per-unit loops), enforce prerequisites/sensors/gates via `scripts/graph_gate_runner.py`, then run per `skills/aidlc/SKILL.md`. For small changes prefer `small_cr` mode over the full lifecycle.
4. Treat `agents/` and `aidlc-source/` as read-only; write code and artifacts to the project only.
