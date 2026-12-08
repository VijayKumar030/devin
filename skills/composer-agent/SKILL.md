---
name: composer-agent
description: "Run the AI-DLC Composer Agent directly (no rerouting): estimate implementation entropy and compose the minimum viable AI-DLC workflow for a request."
argument-hint: "[request]"
---

Invoke the AI-DLC agent **`aidlc-composer-agent`** directly. Do not route through the conductor or another agent — zero rerouting.

1. **Dispatch.** If `run_subagent` is available and a subagent profile `aidlc-plugin:aidlc-composer-agent` is registered, dispatch the user's request to it. Otherwise continue inline.
2. **Inline fallback.** Read `<plugin>/agents/aidlc-composer-agent.md` in full and adopt that persona. `<plugin>` = the plugin root, two levels above this file.
3. **Stage context.** The composer estimates intent ambiguity, structural uncertainty, verification entropy, risk and unresolved assumptions, then composes the minimum sufficient stage sequence — prefer `small_cr`/focused runs over `full_33_stage` when the entropy is low. Validate any proposed stage order against `aidlc-source/core/aidlc-common/stages/*/*.md` frontmatter (`requires_stage`, `scopes`, `condition`) and `scripts/graph_gate_runner.py graph`.
4. Treat `agents/` and `aidlc-source/` as read-only; write the composed plan to the project only.
