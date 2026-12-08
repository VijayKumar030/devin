"""Graph, protocol, sensor and gate enforcement for AI-DLC runs.

Builds the stage graph from the frontmatter of
``aidlc-source/core/aidlc-common/stages/<phase>/<slug>.md`` (33 stages), then
enforces, in order:

1. **Prerequisites** — every ``requires_stage`` entry must be completed (or
   explicitly skipped with reason) in the run state, and every required
   ``consumes`` artifact must exist.
2. **Sensors** — each sensor named in the stage's ``sensors:`` list is checked
   against the produced artifacts. Blocking sensor failures stop the stage;
   advisory findings are reported. Nothing is silently passed.
3. **Gates** — a stage cannot be marked complete until its approval gate is
   approved by a human, or an explicit, audited ``override`` is recorded.
   There is no silent rerouting: enforcement only blocks or records.

All decisions are appended to ``aidlc/audit.jsonl`` via audit_logger and
mirrored into ``aidlc/run-state.json`` via state_manager.

CLI (run from anywhere; pass --plugin-root and --workspace):
    python scripts/graph_gate_runner.py graph
    python scripts/graph_gate_runner.py precheck <slug>
    python scripts/graph_gate_runner.py sensors <slug>
    python scripts/graph_gate_runner.py gate <slug> --approve|--reject|--override "reason"
    python scripts/graph_gate_runner.py complete <slug>
    python scripts/graph_gate_runner.py next
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_logger import AuditLogger  # noqa: E402
from state_manager import StateManager, InvalidTransition  # noqa: E402

PHASE_ORDER = ["initialization", "ideation", "inception", "construction", "operation"]
# Canonical within-phase order where filename sorting is wrong.
PHASE_ORDER_OVERRIDES = {
    "initialization": ["workspace-scaffold", "workspace-detection", "state-init"],
}
STAGES_REL = Path("aidlc-source") / "core" / "aidlc-common" / "stages"
SENSORS_REL = Path("aidlc-source") / "core" / "sensors"
ARTIFACTS_REL = Path("aidlc") / "artifacts"

# Sensors that block stage completion on failure. Others are advisory.
BLOCKING_SENSORS = {"required-sections", "upstream-coverage"}


# --------------------------------------------------------------------------
# Minimal frontmatter parser (stdlib only; handles the AI-DLC stage format)
# --------------------------------------------------------------------------

def _parse_scalar(text: str) -> Any:
    text = text.strip()
    if not text:
        return ""
    if text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        if not inner:
            return []
        return [_parse_scalar(p) for p in _split_inline_list(inner)]
    if text.startswith('"') and text.endswith('"') or text.startswith("'") and text.endswith("'"):
        return text[1:-1]
    low = text.lower()
    if low in ("true", "false"):
        return low == "true"
    if low in ("null", "~"):
        return None
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        pass
    return text


def _split_inline_list(inner: str) -> list[str]:
    parts, depth, cur, in_str, q = [], 0, [], False, ""
    for ch in inner:
        if in_str:
            cur.append(ch)
            if ch == q:
                in_str = False
            continue
        if ch in "\"'":
            in_str, q = True, ch
            cur.append(ch)
        elif ch in "[{":
            depth += 1
            cur.append(ch)
        elif ch in "]}":
            depth -= 1
            cur.append(ch)
        elif ch == "," and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    if cur:
        parts.append("".join(cur))
    return [p.strip() for p in parts if p.strip()]


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Parse a leading ``---`` YAML-ish frontmatter block.

    Supports scalars, inline lists, block lists of scalars, and block lists of
    single-level maps (``- key: value`` followed by deeper-indented keys) —
    sufficient for AI-DLC stage files. Returns (meta, body).
    """
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end == -1:
        return {}, text
    block = text[3:end]
    body = text[end + 4:]
    if body.startswith("\n"):
        body = body[1:]

    meta: dict[str, Any] = {}
    lines = block.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if not m:
            continue
        key, rest = m.group(1), m.group(2).strip()
        if rest:
            meta[key] = _parse_scalar(rest)
            continue
        # Collect following more-indented lines as a block value.
        items: list[Any] = []
        maps: list[dict[str, Any]] = []
        cur_map: dict[str, Any] | None = None
        while i < len(lines):
            nxt = lines[i]
            if not nxt.strip():
                i += 1
                continue
            indent = len(nxt) - len(nxt.lstrip())
            stripped = nxt.strip()
            if indent == 0:
                break
            if stripped.startswith("- "):
                payload = stripped[2:].strip()
                kv = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", payload)
                if kv and ":" in payload:
                    cur_map = {kv.group(1): _parse_scalar(kv.group(2))}
                    maps.append(cur_map)
                else:
                    cur_map = None
                    items.append(_parse_scalar(payload))
                i += 1
                continue
            if cur_map is not None:
                kv = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", stripped)
                if kv:
                    cur_map[kv.group(1)] = _parse_scalar(kv.group(2))
                    i += 1
                    continue
            i += 1
        if maps and not items:
            meta[key] = maps
        elif items and not maps:
            meta[key] = items
        elif maps or items:
            meta[key] = maps + items
        else:
            meta[key] = []
    return meta, body


# --------------------------------------------------------------------------
# Stage graph
# --------------------------------------------------------------------------

@dataclass
class StageNode:
    slug: str
    name: str
    phase: str
    path: Path
    lead_agent: str = ""
    support_agents: list[str] = field(default_factory=list)
    reviewer: str | None = None
    mode: str = "inline"
    execution: str = "ALWAYS"
    condition: str = ""
    requires_stage: list[str] = field(default_factory=list)
    consumes: list[dict[str, Any]] = field(default_factory=list)
    produces: list[str] = field(default_factory=list)
    sensors: list[str] = field(default_factory=list)
    scopes: list[str] = field(default_factory=list)
    summary_confirmation: str = ""

    @staticmethod
    def from_file(path: Path, phase: str) -> "StageNode":
        meta, _ = parse_frontmatter(path.read_text(encoding="utf-8"))
        slug = meta.get("slug") or path.stem
        return StageNode(
            slug=str(slug),
            name=str(meta.get("name", slug)),
            phase=phase,
            path=path,
            lead_agent=str(meta.get("lead_agent", "")),
            support_agents=[str(a) for a in _as_list(meta.get("support_agents"))],
            reviewer=meta.get("reviewer"),
            mode=str(meta.get("mode", "inline")),
            execution=str(meta.get("execution", "ALWAYS")),
            condition=str(meta.get("condition", "")),
            requires_stage=[str(s) for s in _as_list(meta.get("requires_stage"))],
            consumes=[c for c in _as_list(meta.get("consumes")) if isinstance(c, dict)],
            produces=[str(p) for p in _as_list(meta.get("produces"))],
            sensors=[str(s) for s in _as_list(meta.get("sensors"))],
            scopes=[str(s) for s in _as_list(meta.get("scopes"))],
            summary_confirmation=str(meta.get("summary_confirmation", "")),
        )

    def to_dict(self) -> dict[str, Any]:
        d = self.__dict__.copy()
        d["path"] = str(self.path)
        return d


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


class StageGraph:
    """Loads and orders all stage definitions under aidlc-source."""

    def __init__(self, plugin_root: str | Path):
        self.plugin_root = Path(plugin_root)
        self.stages_dir = self.plugin_root / STAGES_REL
        if not self.stages_dir.is_dir():
            raise FileNotFoundError(
                f"stage directory not found: {self.stages_dir}")
        self._nodes: dict[str, StageNode] = {}
        self._load()

    def _load(self) -> None:
        for phase in PHASE_ORDER:
            pdir = self.stages_dir / phase
            if not pdir.is_dir():
                continue
            for f in sorted(pdir.glob("*.md")):
                node = StageNode.from_file(f, phase)
                if node.slug in self._nodes:
                    raise ValueError(f"duplicate stage slug: {node.slug}")
                self._nodes[node.slug] = node

    def get(self, slug: str) -> StageNode:
        if slug not in self._nodes:
            raise KeyError(f"unknown stage {slug!r}; known: {sorted(self._nodes)}")
        return self._nodes[slug]

    def all(self) -> list[StageNode]:
        return [self._nodes[s] for s in self.order()]

    def order(self) -> list[str]:
        """Deterministic lifecycle order: phase order, then filename order."""
        out = []
        for phase in PHASE_ORDER:
            override = PHASE_ORDER_OVERRIDES.get(phase, [])
            seen = set()
            for slug in override:
                if slug in self._nodes and self._nodes[slug].phase == phase:
                    out.append(slug)
                    seen.add(slug)
            for slug in sorted(s for s, n in self._nodes.items()
                               if n.phase == phase and s not in seen):
                out.append(slug)
        return out

    def validate_graph(self) -> list[str]:
        """Return a list of integrity problems (empty == healthy)."""
        problems = []
        for node in self._nodes.values():
            for req in node.requires_stage:
                if req not in self._nodes:
                    problems.append(
                        f"{node.slug}: requires_stage {req!r} does not exist")
            if not node.lead_agent:
                problems.append(f"{node.slug}: missing lead_agent")
        return problems

    def next_after(self, completed: Iterable[str]) -> str | None:
        done = set(completed)
        for slug in self.order():
            if slug not in done:
                return slug
        return None


# --------------------------------------------------------------------------
# Runner: prerequisites, sensors, gates
# --------------------------------------------------------------------------

@dataclass
class PrereqResult:
    ok: bool
    missing_stages: list[str]
    missing_artifacts: list[str]
    skipped_ok: list[str]


@dataclass
class SensorResult:
    name: str
    status: str          # pass | fail | advisory
    blocking: bool
    findings: list[str] = field(default_factory=list)


class GraphGateRunner:
    def __init__(self, plugin_root: str | Path = ".", workspace: str | Path = "."):
        self.plugin_root = Path(plugin_root)
        self.workspace = Path(workspace)
        self.graph = StageGraph(self.plugin_root)
        self.state_mgr = StateManager(self.workspace)
        self.audit = AuditLogger(self.workspace)
        self.artifacts_root = self.workspace / ARTIFACTS_REL

    # -- prerequisites ---------------------------------------------------------
    def check_prerequisites(self, slug: str) -> PrereqResult:
        node = self.graph.get(slug)
        state = self.state_mgr.load() if self.state_mgr.exists() else None
        finished = set(state.completed_stages) | {
            s["stage"] for s in (state.skipped_stages if state else [])
        } if state else set()
        skipped = {s["stage"] for s in state.skipped_stages} if state else set()

        missing_stages = [r for r in node.requires_stage if r not in finished]
        missing_artifacts = []
        for cons in node.consumes:
            if not isinstance(cons, dict):
                continue
            if cons.get("required", True) is False:
                continue
            name = str(cons.get("artifact", ""))
            if name and not self._artifact_exists(name, state):
                missing_artifacts.append(name)
        return PrereqResult(
            ok=not missing_stages and not missing_artifacts,
            missing_stages=missing_stages,
            missing_artifacts=missing_artifacts,
            skipped_ok=sorted(skipped & set(node.requires_stage)),
        )

    def _artifact_exists(self, name: str, state) -> bool:
        # 1. Run-state registry.
        if state:
            for produced in state.artifacts_produced.values():
                for p in produced:
                    if name in Path(str(p)).stem or name in str(p):
                        return True
        # 2. Filesystem: aidlc/artifacts/**/<name>*.md
        if self.artifacts_root.is_dir():
            for hit in self.artifacts_root.rglob(f"*{name}*"):
                if hit.is_file():
                    return True
        return False

    # -- sensors ---------------------------------------------------------------
    def run_sensors(self, slug: str) -> list[SensorResult]:
        node = self.graph.get(slug)
        produced = self._produced_files(slug)
        results = []
        for sensor in node.sensors:
            results.append(self._run_one_sensor(sensor, slug, produced))
        # Persist results.
        if self.state_mgr.exists():
            run_id = self.state_mgr.load().run_id
            self.audit.run_id = run_id
        for r in results:
            self.audit.sensor_result(
                slug, r.name, r.status == "pass", r.blocking, r.findings)
        return results

    def _produced_files(self, slug: str) -> list[Path]:
        stage_dir = self.artifacts_root / self.graph.get(slug).phase / slug
        if stage_dir.is_dir():
            return sorted(p for p in stage_dir.rglob("*") if p.is_file())
        return []

    def _run_one_sensor(self, sensor: str, slug: str,
                        produced: list[Path]) -> SensorResult:
        name = sensor if sensor.startswith("aidlc-") else f"aidlc-{sensor}"
        blocking = sensor in BLOCKING_SENSORS or name in BLOCKING_SENSORS
        findings: list[str] = []

        if sensor in ("required-sections", "aidlc-required-sections"):
            if not produced:
                findings.append(f"no artifacts found for stage {slug!r} "
                                f"under {self.artifacts_root}")
                return SensorResult(name, "fail", blocking, findings)
            for f in produced:
                text = f.read_text(encoding="utf-8", errors="replace")
                if not text.strip():
                    findings.append(f"{f.name}: empty artifact")
                elif not re.search(r"^#{1,6}\s", text, re.M):
                    findings.append(f"{f.name}: no markdown headings "
                                    f"(required-sections)")
            status = "fail" if findings else "pass"
        elif sensor in ("upstream-coverage", "aidlc-upstream-coverage"):
            node = self.graph.get(slug)
            state = self.state_mgr.load() if self.state_mgr.exists() else None
            missing = []
            for cons in node.consumes:
                if isinstance(cons, dict) and cons.get("required", True) is not False:
                    art = str(cons.get("artifact", ""))
                    if art and not self._artifact_exists(art, state):
                        missing.append(art)
            if missing:
                findings.append(f"missing upstream artifacts: {missing}")
                status = "fail"
            else:
                status = "pass"
        else:
            # Advisory sensors (linter, type-check, claim-sources,
            # traceability, ...): they need external toolchains or human
            # judgement. Report, never silently pass.
            status = "advisory"
            findings.append(
                f"sensor {name} requires external tooling/judgement; "
                f"manual review advised (definition: "
                f"aidlc-source/core/sensors/{name}.md)")
        return SensorResult(name, status, blocking, findings)

    # -- gates -----------------------------------------------------------------
    def gate_status(self, slug: str) -> str:
        """approved | override | rejected | pending"""
        if not self.state_mgr.exists():
            return "pending"
        rec = self.state_mgr.load().gate_approvals.get(slug)
        if not rec:
            return "pending"
        return rec["decision"]

    def record_gate(self, slug: str, decision: str, approver: str,
                    reason: str | None = None) -> None:
        self.graph.get(slug)  # validates slug
        if self.state_mgr.exists():
            self.state_mgr.update(
                lambda s: s.record_gate(slug, decision, approver, reason))
            run_id = self.state_mgr.load().run_id
            self.audit.run_id = run_id
        self.audit.gate(slug, decision, approver=approver, reason=reason)
        if self.state_mgr.exists():
            state = self.state_mgr.load()
            if decision in ("approved", "override") and state.current_stage == slug \
                    and state.status == "blocked_at_gate":
                state.current_stage = None
                state.status = "running"
                self.state_mgr.save(state)

    def complete_stage(self, slug: str, agent: str | None = None,
                       artifacts: list[str] | None = None) -> None:
        """Mark a stage complete — refused unless its gate is approved/overridden."""
        node = self.graph.get(slug)
        gate = self.gate_status(slug)
        if gate not in ("approved", "override"):
            self.audit.gate(slug, "blocked", reason="completion attempted without gate approval")
            raise GateBlocked(
                f"stage {slug!r} cannot complete: gate is {gate!r}. "
                f"Run `gate {slug} --approve` or `--override \"reason\"` first.")
        agent = agent or node.lead_agent
        if self.state_mgr.exists():
            state = self.state_mgr.load()
            self.audit.run_id = state.run_id
            state.start_stage(slug) if state.current_stage != slug else None
            state.complete_stage(slug, artifacts=artifacts or [], agent=agent)
            self.state_mgr.save(state)
        for art in artifacts or []:
            self.audit.artifact_handoff(slug, art, "produced", producer=agent)
        self.audit.stage_complete(slug, agent or "", artifacts=artifacts or [])

    def begin_stage(self, slug: str) -> PrereqResult:
        """Full pre-flight: prerequisites + sensors. Does not mutate state."""
        pre = self.check_prerequisites(slug)
        if not pre.ok:
            return pre
        sensors = self.run_sensors(slug)
        blocking_fail = [s for s in sensors
                         if s.blocking and s.status == "fail"]
        if blocking_fail:
            pre.ok = False
        return pre


class GateBlocked(RuntimeError):
    pass


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="AI-DLC graph/gate/sensor runner")
    ap.add_argument("--plugin-root", default=".")
    ap.add_argument("--workspace", default=".")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("graph", help="dump the stage graph as JSON")
    sub.add_parser("validate-graph", help="check graph integrity")

    p = sub.add_parser("precheck", help="validate prerequisites for a stage")
    p.add_argument("slug")

    p = sub.add_parser("sensors", help="run sensors for a stage")
    p.add_argument("slug")

    p = sub.add_parser("gate", help="record a gate decision")
    p.add_argument("slug")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--approve", action="store_true")
    g.add_argument("--reject", action="store_true")
    g.add_argument("--override", dest="override", metavar="REASON")
    p.add_argument("--approver", default="operator")

    p = sub.add_parser("complete", help="mark stage complete (gate must pass)")
    p.add_argument("slug")
    p.add_argument("--agent", default=None)
    p.add_argument("--artifact", action="append", default=[])

    sub.add_parser("next", help="next incomplete stage in lifecycle order")

    args = ap.parse_args(argv)
    try:
        runner = GraphGateRunner(args.plugin_root, args.workspace)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.cmd == "graph":
        print(json.dumps([n.to_dict() for n in runner.graph.all()], indent=2))
        return 0
    if args.cmd == "validate-graph":
        problems = runner.graph.validate_graph()
        if problems:
            for p in problems:
                print(f"PROBLEM: {p}")
            return 1
        print(f"ok: {len(runner.graph.all())} stages, graph integrity verified")
        return 0
    if args.cmd == "precheck":
        res = runner.check_prerequisites(args.slug)
        print(json.dumps(res.__dict__, indent=2))
        return 0 if res.ok else 1
    if args.cmd == "sensors":
        results = runner.run_sensors(args.slug)
        ok = True
        for r in results:
            print(f"[{r.status.upper()}]{' BLOCKING' if r.blocking else ''} "
                  f"{r.name}: {'; '.join(r.findings) or 'clean'}")
            if r.blocking and r.status == "fail":
                ok = False
        return 0 if ok else 1
    if args.cmd == "gate":
        if args.approve:
            runner.record_gate(args.slug, "approved", args.approver)
        elif args.reject:
            runner.record_gate(args.slug, "rejected", args.approver)
        else:
            runner.record_gate(args.slug, "override", args.approver,
                               reason=args.override)
        print(f"gate recorded for {args.slug}")
        return 0
    if args.cmd == "complete":
        try:
            runner.complete_stage(args.slug, agent=args.agent,
                                  artifacts=args.artifact)
        except GateBlocked as exc:
            print(f"BLOCKED: {exc}", file=sys.stderr)
            return 1
        print(f"completed {args.slug}")
        return 0
    if args.cmd == "next":
        if runner.state_mgr.exists():
            state = runner.state_mgr.load()
            done = set(state.completed_stages) | {
                s["stage"] for s in state.skipped_stages}
            print(runner.graph.next_after(done) or "(lifecycle complete)")
        else:
            print(runner.graph.order()[0])
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
