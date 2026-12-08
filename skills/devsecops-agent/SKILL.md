---
name: devsecops-agent
description: "Run the AI-DLC DevSecOps Agent directly (no rerouting): threat modelling, security requirements, secure design review and security pipeline integration."
argument-hint: "[request or stage-slug]"
---

Invoke the AI-DLC agent **`aidlc-devsecops-agent`** directly. Do not route through the conductor or another agent — zero rerouting.

1. **Dispatch.** If `run_subagent` is available and a subagent profile `aidlc-plugin:aidlc-devsecops-agent` is registered, dispatch the user's request to it. Otherwise continue inline.
2. **Inline fallback.** Read `<plugin>/agents/aidlc-devsecops-agent.md` in full and adopt that persona. `<plugin>` = the plugin root, two levels above this file.
3. **Stage context.** This agent supports `practices-discovery`, `nfr-requirements`, `infrastructure-design`, `build-and-test`, `environment-provisioning` — join only as the stage file's `support_agents`/protocol directs. Load the stage file under `aidlc-source/core/aidlc-common/stages/<phase>/` plus `stage-protocol.md`; enforce gates via `scripts/graph_gate_runner.py`.
4. Treat `agents/` and `aidlc-source/` as read-only; write outputs to the project only.
