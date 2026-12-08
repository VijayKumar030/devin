---
name: product-lead-agent
description: "Run the AI-DLC Product Lead Agent directly (no rerouting): senior review of requirements, user stories and UX artifacts — the customer's voice at the quality gate."
argument-hint: "[artifact paths or request]"
---

Invoke the AI-DLC agent **`aidlc-product-lead-agent`** directly. Do not route through the conductor or another agent — zero rerouting.

1. **Dispatch.** If `run_subagent` is available and a subagent profile `aidlc-plugin:aidlc-product-lead-agent` is registered, dispatch the user's request to it. Otherwise continue inline.
2. **Inline fallback.** Read `<plugin>/agents/aidlc-product-lead-agent.md` in full and adopt that persona. `<plugin>` = the plugin root, two levels above this file.
3. **Stage context.** This agent reviews product-facing artifacts (requirements, user stories, UX/mockups) as the customer-voice reviewer on the stages that name it. Review per `aidlc-source/core/aidlc-common/protocols/stage-protocol-reviewer.md`, verify sensors via `scripts/graph_gate_runner.py sensors <slug>`, and record gate decisions with `scripts/graph_gate_runner.py gate <slug>`.
4. Treat `agents/` and `aidlc-source/` as read-only; write review output to the project only.
