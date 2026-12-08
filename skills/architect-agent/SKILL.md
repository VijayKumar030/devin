---
name: architect-agent
description: "Run the AI-DLC Architect Agent directly (no rerouting): feasibility, domain design, units generation, contract design, functional design, NFR requirements and NFR design."
argument-hint: "[request or stage-slug]"
---

Invoke the AI-DLC agent **`aidlc-architect-agent`** directly. Do not route through the conductor or another agent — zero rerouting.

1. **Dispatch.** If `run_subagent` is available and a subagent profile `aidlc-plugin:aidlc-architect-agent` is registered (Devin CLI/Desktop), dispatch the user's request to it as the task. In cloud sessions or when the profile is absent, continue inline.
2. **Inline fallback.** Read `<plugin>/agents/aidlc-architect-agent.md` in full and adopt that persona. `<plugin>` = the plugin root, two levels above this file.
3. **Stage context.** Read `rules/aidlc-routing.md`. If the request maps to a stage this agent leads — `feasibility`, `domain-design`, `units-generation`, `contract-design`, `functional-design`, `nfr-requirements`, `nfr-design` (under `aidlc-source/core/aidlc-common/stages/<phase>/`) — load the stage file plus `aidlc-source/core/aidlc-common/protocols/stage-protocol.md` and its named protocol modules, enforce prerequisites/sensors/gates via `scripts/graph_gate_runner.py` (`precheck`, `sensors`, `gate`, `complete`), then run the stage per `skills/aidlc/SKILL.md`. If the request is unstaged, perform the agent's scoped work and report the artifacts.
4. Treat `agents/` and `aidlc-source/` as read-only; write outputs to the project only (`<project>/aidlc/artifacts/<phase>/<stage>/`).
