---
name: lifecycle
description: "Run the complete 33-stage AI-DLC lifecycle end-to-end (initialization, ideation, inception, construction, operation) with gates, reviewers, sensors and scope filtering."
argument-hint: "[scope-slug] [request]"
---

Run the **complete AI-DLC lifecycle** — all 33 stages in
`aidlc-source/core/aidlc-common/stages/` order (initialization → ideation →
inception → construction → operation).

`<plugin>` is the plugin root: the directory two levels above this file (it
contains `agents/`, `aidlc-source/`, `skills/`, `rules/`, `scripts/`). Treat
`agents/` and `aidlc-source/` as read-only; write all outputs to the project,
never the plugin.

Follow the conductor's full-workflow procedure (`skills/aidlc/SKILL.md`,
Step 4b) exactly:

1. **Initialize state.** `python <plugin>/scripts/state_manager.py
   --workspace <project> init --mode full_33_stage`.
2. **Initialize stages.** Run the three initialization stages in order:
   `workspace-scaffold`, `workspace-detection`, `state-init`.
3. **Scope.** Run `scope-definition`. If the user passed a scope slug (e.g.
   `aidlc-classic`, `aidlc-mvp`, `aidlc-feature`, `aidlc-bugfix`), use the
   matching file in `aidlc-source/core/scopes/`; otherwise default to
   `aidlc-classic` and confirm with the user.
4. **Walk all 33 stages** in graph order
   (`graph_gate_runner.py graph`). For each stage:
   - `graph_gate_runner.py precheck <slug>` before starting; `sensors <slug>`
     after producing artifacts.
   - Skip it **only** when its `scopes:` list excludes the chosen scope or its
     `condition` does not hold — state the skip in one line and record it via
     `state_manager.py skip-stage`. Never skip silently, and never run a stage
     whose required `requires_stage`/`consumes` prerequisites are missing
     without first offering to run them.
   - Load the stage file, `aidlc-source/core/aidlc-common/protocols/
     stage-protocol.md` plus every protocol module it names, the lead agent's
     `agents/aidlc-<agent>.md`, `aidlc-source/core/knowledge/<agent>/` +
     `knowledge/aidlc-shared/`, and the stage's `sensors:` definitions under
     `aidlc-source/core/sensors/`.
   - Execute as the stage's `lead_agent`. When `mode: subagent` and a
     `run_subagent` profile `aidlc-plugin:aidlc-<agent>` exists (Devin
     CLI/Desktop), dispatch it; in cloud sessions or when the profile is
     absent, read the agent file and work inline as that agent.
   - Honour `support_agents`, `reviewer` (up to `reviewer_max_iterations`),
     and `sensors:` (blocking findings must be fixed or explicitly overridden
     by the user).
   - **HARD STOP at every approval gate.** Record each decision with
     `graph_gate_runner.py gate <slug> --approve|--reject|--override "reason"`.
     Never approve on the user's behalf; overrides must state a reason and are
     written to the audit log.
   - Complete with `graph_gate_runner.py complete <slug>` — it refuses without
     a gate decision.
5. **Construction loops.** Stages with `for_each: unit-of-work` repeat per
   unit per `stage-protocol-construction.md` / `stage-protocol-checkpoint.md`.
6. **Phase boundaries.** Run `stage-protocol-governance.md` §13 at each phase
   transition.
7. **Bookkeeping.** State lives in `<project>/aidlc/run-state.json`; the audit
   trail in `<project>/aidlc/audit.jsonl` is append-only. The Bun engine under
   `aidlc-source/core/tools/` is optional — the Python scripts cover state,
   gates, sensors and audit.
8. **Knowledge/context stages.** Include the knowledge and memory stages the
   stage files call for — do not bypass `practices-discovery`,
   `domain-design`, `nfr-*`, `observability-setup`, or any other stage because
   it is not code.

Finish by reporting: artifacts produced (paths), every gate outcome, stages
skipped and why, and the final state of the lifecycle.
