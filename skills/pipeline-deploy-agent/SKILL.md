---
name: pipeline-deploy-agent
description: "Run the AI-DLC Pipeline & Deploy Agent directly (no rerouting): practices discovery, CI pipeline, deployment pipeline and deployment execution."
argument-hint: "[request or stage-slug]"
---

Invoke the AI-DLC agent **`aidlc-pipeline-deploy-agent`** directly. Do not route through the conductor or another agent — zero rerouting.

1. **Dispatch.** If `run_subagent` is available and a subagent profile `aidlc-plugin:aidlc-pipeline-deploy-agent` is registered, dispatch the user's request to it. Otherwise continue inline.
2. **Inline fallback.** Read `<plugin>/agents/aidlc-pipeline-deploy-agent.md` in full and adopt that persona. `<plugin>` = the plugin root, two levels above this file.
3. **Stage context.** If the request maps to a stage this agent leads — `practices-discovery`, `ci-pipeline`, `deployment-pipeline`, `deployment-execution` — load the stage file under `aidlc-source/core/aidlc-common/stages/<phase>/`, `stage-protocol.md` and named protocol modules, enforce prerequisites/sensors/gates via `scripts/graph_gate_runner.py`, then run per `skills/aidlc/SKILL.md`.
4. Treat `agents/` and `aidlc-source/` as read-only; write outputs to the project only. Never execute real deployments unless the user explicitly asks.
