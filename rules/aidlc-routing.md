---
description: "AI-DLC routing: map an SDLC request to its stage and to exactly one AI-DLC agent in agents/. Use whenever the aidlc skill selects an agent."
trigger: model_decision
---

# AI-DLC Routing

The single `aidlc` skill applies this rule. Evaluate in order; the first match wins.

Stage metadata lives in the frontmatter of each file under
`aidlc-source/core/aidlc-common/stages/<phase>/<slug>.md` (33 stages across
`initialization`, `ideation`, `inception`, `construction`, `operation`). There
is no INDEX file in this layout — `scripts/graph_gate_runner.py` builds the
stage graph from that frontmatter.

## 1. Command routing

| Request | Route |
| --- | --- |
| `/aidlc` or "run the full AI-DLC workflow" | Full workflow: all 33 stages in phase order, filtered by scope |
| `/aidlc <stage-slug>` (e.g. `/aidlc code-generation`) | That stage only; agent = the stage's `lead_agent` |
| `/aidlc <agent-name>` | That agent only; pick its stage from `lead_agent` frontmatter |
| `/<agent-name>` (e.g. `/architect-agent`) | That agent only — zero rerouting, see §3 |
| Names an agent (e.g. "use aidlc-quality-agent") | That agent only |

## 2. Intent routing (no command, no agent name)

| SDLC area | Signals | Agent | Typical stages |
| --- | --- | --- | --- |
| Requirements | idea, intent, scope, requirements, user stories, market research | `aidlc-product-agent` | intent-capture, market-research, scope-definition, requirements-analysis, user-stories |
| Requirements Review | review/challenge requirements, stories or UX | `aidlc-product-lead-agent` | reviewer of ideation/inception product artifacts |
| Design | UX, UI, wireframes, mockups, accessibility | `aidlc-design-agent` | rough-mockups, refined-mockups |
| Architecture | feasibility, components, domain model, contracts, NFRs, ADRs | `aidlc-architect-agent` | feasibility, domain-design, units-generation, contract-design, functional-design, nfr-requirements, nfr-design |
| Architecture Review | review/critique an architecture, design or code plan | `aidlc-architecture-reviewer-agent` | reviewer of stages with `reviewer: aidlc-architecture-reviewer-agent` |
| Cloud Platform | AWS, infrastructure design, environments | `aidlc-aws-platform-agent` | infrastructure-design, environment-provisioning |
| Development | implement, code, refactor, fix, reverse engineering | `aidlc-developer-agent` | reverse-engineering, code-generation |
| Testing | tests, test strategy, build and test, performance | `aidlc-quality-agent` | build-and-test, performance-validation |
| Security | threat model, vulnerabilities, secure design, DevSecOps | `aidlc-devsecops-agent` | support on practices-discovery, nfr-requirements, infrastructure-design, build-and-test, environment-provisioning |
| Deployment | CI/CD, pipeline, release, deploy, rollout | `aidlc-pipeline-deploy-agent` | practices-discovery, ci-pipeline, deployment-pipeline, deployment-execution |
| Operations | monitoring, observability, incidents, SRE, feedback | `aidlc-operations-agent` | observability-setup, incident-response, feedback-optimization |
| Compliance | regulation, privacy, data classification, audit | `aidlc-compliance-agent` | support on feasibility, nfr-requirements, infrastructure-design, environment-provisioning |
| Delivery Governance | team, plan, Bolts, sequencing, handoffs | `aidlc-delivery-agent` | team-formation, delivery-planning, approval-handoff |
| Workflow composition | "which stages do I need", tailor the workflow | `aidlc-composer-agent` | scope-definition (plan composition) |

## 3. Resolution rules — zero rerouting

- **Explicit agent invocation wins absolutely.** When the user invokes
  `/<agent-name>` or names an agent, run ONLY `agents/aidlc-<agent-name>.md`.
  Never substitute the conductor, a different agent, or a different stage.
  The matching `skills/<agent-name>/SKILL.md` exists for exactly this.
- **Stage beats intent.** Once the stage is known, its `lead_agent` frontmatter
  is the agent. `support_agents` and `reviewer` join only as that stage file
  directs.
- **Ambiguous intent.** Pick the agent whose area covers the requested
  output (artifact), not the topic. If two still fit, ask the person once.
- **No row matches.** Compare the request with the `description` frontmatter
  of every `agents/*.md` and pick the best fit.
- **Never** start the full 33-stage workflow for a single-agent request, and
  never run more than one lead agent per bounded request. Prefer a focused
  stage or `small_cr` run over a full lifecycle to conserve credits.
