# aidlc-plugin

Production-ready [AI-DLC](https://github.com/VijayKumar030/aidlc-workflows)
(AI-Driven Development Life Cycle) plugin for Devin. It ships the complete
33-stage lifecycle, all 14 specialist agents **unmodified**, the full
workflow/stage/protocol/sensor/gate/graph source assets, explicit per-agent
slash commands, and Python enforcement for run state, prerequisites, sensors,
approval gates and an append-only audit trail.

## Repository layout

```
.devin-plugin/plugin.json   Plugin manifest ("skills": "./skills", "agents": "./agents")
agents/                     14 AI-DLC agent definitions (aidlc-*.md), byte-identical copies
aidlc-source/                AI-DLC source (trimmed to runtime-relevant assets):
                            core/{aidlc-common(stages+protocols), sensors,
                            scopes, knowledge, memory, templates}
rules/aidlc-routing.md      Intent/command → stage → agent routing table
skills/
  aidlc/SKILL.md            Conductor: /aidlc and /aidlc-plugin:aidlc
  lifecycle/SKILL.md        /lifecycle — full 33-stage run
  <agent>/SKILL.md          14 per-agent commands (see below)
scripts/
  state_manager.py          Run state: run_id, mode, stage, artifacts, gates,
                            checkpoints, pause/resume/recovery
  graph_gate_runner.py      Stage graph from frontmatter; prerequisite, sensor
                            and gate enforcement
  audit_logger.py           Append-only JSONL audit trail
  adk_extension_host.py     Plug-and-play hook host for future ADK capabilities
schemas/                    JSON Schemas: run-state, audit-event, stage-graph
tests/                      unittest/pytest suite (48 tests)
```

`agents/` and `aidlc-source/` are **read-only reference material**. Nothing in
this plugin modifies them; all run outputs go to the target project's
`aidlc/` directory. The upstream Bun engine (`core/tools/`), other-harness
hook adapters (`core/hooks/`), upstream harness skills (`core/skills/`) and
the duplicate in-source agent copies (`core/agents/`) are intentionally not
shipped — the plugin's `scripts/` cover state, gates, sensors and audit.

## Slash commands

### Conductor

| Command | Behavior |
| --- | --- |
| `/aidlc` or `/aidlc-plugin:aidlc` | Conductor: classify the request, pick stage + agent, run it, stop at the gate |
| `/aidlc <stage-slug>` | Run exactly one stage (e.g. `/aidlc code-generation`) |
| `/aidlc <agent-name>` | Run work for one agent |
| `/lifecycle` | Complete 33-stage lifecycle end-to-end |

### Per-agent commands (zero rerouting)

Each command runs **only** the named agent — it never substitutes the
conductor, another agent, or a different stage:

| Command | Agent file | Leads stages |
| --- | --- | --- |
| `/architect-agent` | `agents/aidlc-architect-agent.md` | feasibility, domain-design, units-generation, contract-design, functional-design, nfr-requirements, nfr-design |
| `/architecture-reviewer-agent` | `agents/aidlc-architecture-reviewer-agent.md` | reviewer of architecture artifacts |
| `/product-agent` | `agents/aidlc-product-agent.md` | intent-capture, market-research, scope-definition, requirements-analysis, user-stories |
| `/product-lead-agent` | `agents/aidlc-product-lead-agent.md` | reviewer of requirements/stories/UX |
| `/design-agent` | `agents/aidlc-design-agent.md` | rough-mockups, refined-mockups |
| `/developer-agent` | `agents/aidlc-developer-agent.md` | reverse-engineering, code-generation |
| `/quality-agent` | `agents/aidlc-quality-agent.md` | build-and-test, performance-validation |
| `/aws-platform-agent` | `agents/aidlc-aws-platform-agent.md` | infrastructure-design, environment-provisioning |
| `/pipeline-deploy-agent` | `agents/aidlc-pipeline-deploy-agent.md` | practices-discovery, ci-pipeline, deployment-pipeline, deployment-execution |
| `/devsecops-agent` | `agents/aidlc-devsecops-agent.md` | security support across NFR/infra/build stages |
| `/compliance-agent` | `agents/aidlc-compliance-agent.md` | compliance support across feasibility/NFR/infra/env |
| `/operations-agent` | `agents/aidlc-operations-agent.md` | observability-setup, incident-response, feedback-optimization |
| `/delivery-agent` | `agents/aidlc-delivery-agent.md` | team-formation, delivery-planning, approval-handoff |
| `/composer-agent` | `agents/aidlc-composer-agent.md` | workflow composition / entropy estimation |

Support-only agents (`compliance-agent`, `devsecops-agent`, the two reviewer
agents, `composer-agent`) join stages only as the stage file directs.

## Execution modes

State manager supports three modes (`state_manager.py init --mode ...`):

- **`full_33_stage`** — `/aidlc` or `/lifecycle`: every stage in order, scope-filtered.
- **`small_cr`** — focused change requests: only the stages the change needs. Preferred for bugs/small features to conserve credits.
- **`direct_agent`** — a single `/<agent>` invocation with no lifecycle.

## Enforcement (scripts/)

Everything below is enforced by code, not just prompt text:

- **State** — `scripts/state_manager.py` persists `aidlc/run-state.json`
  (atomic writes): `run_id`, `mode`, `status` (`running`, `paused`,
  `blocked_at_gate`, `completed`, `failed`), `current_stage`,
  `completed_stages`, `skipped_stages`, `artifacts_produced/consumed`,
  `gate_approvals`, `checkpoints`. Supports `pause`, `resume`, `recover`
  (auto-pauses interrupted runs), `checkpoint`.
- **Graph/protocols** — `scripts/graph_gate_runner.py` builds the stage graph
  from `aidlc-source/.../stages/*/*.md` frontmatter (`requires_stage`,
  `consumes`, `produces`, `sensors`, `scopes`, `condition`, `lead_agent`,
  `reviewer`, `mode`). `validate-graph` verifies integrity (all 33 stages,
  all prerequisite references resolve).
- **Prerequisites** — `precheck <slug>` fails if required stages are
  incomplete or required `consumes` artifacts are missing (checks both the
  state registry and `aidlc/artifacts/**`).
- **Sensors** — `sensors <slug>` evaluates each stage sensor against produced
  artifacts. `required-sections` and `upstream-coverage` are blocking; others
  (linter, type-check, claim-sources, traceability) are reported as advisory —
  never silently passed.
- **Gates** — `complete <slug>` is refused (`GateBlocked`) until
  `gate <slug> --approve` or `--override "reason"` is recorded. Rejections
  block. Overrides require an explicit reason and are written to the audit
  log. The runner never approves on your behalf.
- **Audit** — `scripts/audit_logger.py` appends every stage start/complete,
  agent invocation, artifact handoff, sensor result and gate decision to
  `aidlc/audit.jsonl` (append-only, monotonic `seq`, `verify` checks
  integrity). Schema: `schemas/audit-event.schema.json`.
- **Extensibility** — `scripts/adk_extension_host.py` discovers hooks in
  `<workspace>/aidlc/extensions/*.py` or `<plugin>/extensions/*.py` and
  dispatches lifecycle events (`stage_start`, `gate_decision`,
  `sensor_result`, …) without touching AI-DLC files. Extension failures are
  isolated and audited.

### CLI cheat sheet

```bash
P=scripts  # run from plugin root or use absolute paths
python $P/state_manager.py --workspace <proj> init --mode small_cr
python $P/graph_gate_runner.py --plugin-root . --workspace <proj> validate-graph
python $P/graph_gate_runner.py --plugin-root . --workspace <proj> precheck intent-capture
python $P/graph_gate_runner.py --plugin-root . --workspace <proj> sensors intent-capture
python $P/graph_gate_runner.py --plugin-root . --workspace <proj> gate intent-capture --approve --approver <you>
python $P/graph_gate_runner.py --plugin-root . --workspace <proj> complete intent-capture --agent aidlc-product-agent --artifact aidlc/artifacts/ideation/intent-capture/intent-statement.md
python $P/audit_logger.py --workspace <proj> tail -n 20
python $P/adk_extension_host.py --plugin-root . --workspace <proj> list
```

## Zero-rerouting rules

1. An explicit `/<agent>` command or named agent runs **only**
   `agents/aidlc-<agent>.md`. No conductor substitution, no stage substitution.
2. Routing (`rules/aidlc-routing.md`) applies only when intent is ambiguous —
   first match wins, and the stage's `lead_agent` is authoritative once a
   stage is known.
3. Gates are never auto-approved; overrides are explicit, reasoned and audited.
4. `agents/` and `aidlc-source/` are immutable — report a missing file path
   rather than guessing its content.

## Tests

```bash
python -m pytest tests/ -q
```

48 tests covering state transitions, audit integrity, frontmatter parsing,
stage-graph integrity against the real 33-stage source, prerequisite/sensor/
gate enforcement, and the extension host.
