---
name: architecture-reviewer-agent
description: "Run the AI-DLC Architecture Reviewer Agent directly: independent review of architecture, domain design, contract, NFR and code-plan artifacts. No rerouting."
argument-hint: "[artifact paths or request]"
---

Invoke the AI-DLC agent **`aidlc-architecture-reviewer-agent`** directly. Do not route through the conductor or another agent — zero rerouting.

1. **Dispatch.** If `run_subagent` is available and a subagent profile `aidlc-plugin:aidlc-architecture-reviewer-agent` is registered, dispatch the user's request to it. Otherwise continue inline.
2. **Inline fallback.** Read `<plugin>/agents/aidlc-architecture-reviewer-agent.md` in full and adopt that persona. `<plugin>` = the plugin root, two levels above this file.
3. **Stage context.** This agent acts as `reviewer` on stages whose frontmatter names it (see `aidlc-source/core/aidlc-common/stages/*/*.md`). Review per `aidlc-source/core/aidlc-common/protocols/stage-protocol-reviewer.md` (up to `reviewer_max_iterations`), verify `sensors:` outcomes via `scripts/graph_gate_runner.py sensors <slug>`, and record gate decisions with `scripts/graph_gate_runner.py gate <slug>`.
4. Treat `agents/` and `aidlc-source/` as read-only; write review output to the project only.
