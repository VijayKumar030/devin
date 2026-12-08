"""Workflow state management for AI-DLC plugin runs.

Persists run state to ``<workspace>/aidlc/run-state.json`` (atomic writes).
Tracks run id, execution mode, current stage, completed stages, artifact
production/consumption, status, checkpoints, and supports pause / resume /
recovery after interruption or gate blocks.

Execution modes: ``full_33_stage``, ``small_cr``, ``direct_agent``.
Statuses: ``running``, ``paused``, ``blocked_at_gate``, ``completed``, ``failed``.

CLI:
    python scripts/state_manager.py --workspace . init --mode full_33_stage
    python scripts/state_manager.py --workspace . status
    python scripts/state_manager.py --workspace . start-stage <slug>
    python scripts/state_manager.py --workspace . complete-stage <slug> --agent <agent> --artifact <path> ...
    python scripts/state_manager.py --workspace . pause|resume|fail|checkpoint "note"
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

STATE_REL_PATH = Path("aidlc") / "run-state.json"

EXECUTION_MODES = {"full_33_stage", "small_cr", "direct_agent"}
STATUSES = {"running", "paused", "blocked_at_gate", "completed", "failed"}
TERMINAL_STATUSES = {"completed", "failed"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@dataclass
class RunState:
    run_id: str
    mode: str
    status: str = "running"
    current_stage: str | None = None
    completed_stages: list[str] = field(default_factory=list)
    skipped_stages: list[str] = field(default_factory=list)
    artifacts_produced: dict[str, list[str]] = field(default_factory=dict)
    artifacts_consumed: dict[str, list[str]] = field(default_factory=dict)
    gate_approvals: dict[str, dict[str, Any]] = field(default_factory=dict)
    checkpoints: list[dict[str, Any]] = field(default_factory=list)
    scope: str | None = None
    error: str | None = None
    created_at: str = field(default_factory=utc_now)
    updated_at: str = field(default_factory=utc_now)

    # -- transitions -----------------------------------------------------------
    def _touch(self):
        self.updated_at = utc_now()

    def start_stage(self, slug: str) -> None:
        if self.status in TERMINAL_STATUSES:
            raise InvalidTransition(f"cannot start stage on {self.status} run")
        if self.status == "paused":
            raise InvalidTransition("run is paused; resume before starting a stage")
        self.current_stage = slug
        self.status = "running"
        self._touch()

    def complete_stage(self, slug: str, artifacts: list[str] | None = None,
                       agent: str | None = None) -> None:
        if slug != self.current_stage:
            raise InvalidTransition(
                f"stage {slug!r} is not current (current={self.current_stage!r})")
        if slug not in self.completed_stages:
            self.completed_stages.append(slug)
        if artifacts:
            self.artifacts_produced.setdefault(slug, []).extend(artifacts)
        self.current_stage = None
        self.status = "running"
        self._touch()

    def skip_stage(self, slug: str, reason: str) -> None:
        self.skipped_stages.append({"stage": slug, "reason": reason, "at": utc_now()})
        self._touch()

    def consume_artifacts(self, slug: str, artifacts: list[str]) -> None:
        self.artifacts_consumed.setdefault(slug, []).extend(artifacts)
        self._touch()

    def record_gate(self, slug: str, decision: str, approver: str,
                    reason: str | None = None) -> None:
        self.gate_approvals[slug] = {
            "decision": decision, "approver": approver,
            "reason": reason, "at": utc_now(),
        }
        self._touch()

    def block_at_gate(self, slug: str) -> None:
        self.current_stage = slug
        self.status = "blocked_at_gate"
        self._touch()

    def pause(self) -> None:
        if self.status in TERMINAL_STATUSES:
            raise InvalidTransition(f"cannot pause a {self.status} run")
        self.status = "paused"
        self._touch()

    def resume(self) -> None:
        if self.status != "paused":
            raise InvalidTransition(f"cannot resume from {self.status}")
        self.status = "blocked_at_gate" if self.current_stage else "running"
        # If we were blocked mid-stage at a gate, stay blocked until approval.
        if self.current_stage and self.current_stage in self.gate_approvals:
            dec = self.gate_approvals[self.current_stage]["decision"]
            self.status = "running" if dec in ("approved", "override") else "blocked_at_gate"
        self._touch()

    def checkpoint(self, note: str) -> dict[str, Any]:
        cp = {"at": utc_now(), "note": note, "stage": self.current_stage,
              "completed": len(self.completed_stages)}
        self.checkpoints.append(cp)
        self._touch()
        return cp

    def fail(self, error: str) -> None:
        self.status = "failed"
        self.error = error
        self._touch()

    def complete(self) -> None:
        self.status = "completed"
        self.current_stage = None
        self._touch()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class InvalidTransition(RuntimeError):
    pass


class StateManager:
    """Load/save RunState for a workspace."""

    def __init__(self, workspace: str | os.PathLike = "."):
        self.workspace = Path(workspace)
        self.path = self.workspace / STATE_REL_PATH

    def exists(self) -> bool:
        return self.path.exists()

    def create(self, mode: str, scope: str | None = None,
               run_id: str | None = None) -> RunState:
        if mode not in EXECUTION_MODES:
            raise ValueError(f"mode must be one of {sorted(EXECUTION_MODES)}")
        state = RunState(run_id=run_id or uuid.uuid4().hex[:12],
                         mode=mode, scope=scope)
        self.save(state)
        return state

    def load(self) -> RunState:
        if not self.exists():
            raise FileNotFoundError(
                f"no run state at {self.path}; run `state_manager.py init` first")
        data = json.loads(self.path.read_text(encoding="utf-8"))
        return RunState(**{k: v for k, v in data.items() if k in RunState.__dataclass_fields__})

    def save(self, state: RunState) -> None:
        state.updated_at = utc_now()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state.to_dict(), indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, self.path)

    def update(self, fn) -> RunState:
        """Load, mutate via fn(state), save, return."""
        state = self.load()
        fn(state)
        self.save(state)
        return state

    def recover(self) -> RunState:
        """Load the latest state after interruption. A run left in
        ``running``/``blocked_at_gate`` resumes as ``paused`` so the operator
        explicitly continues it; completed/failed states are returned as-is."""
        state = self.load()
        if state.status in ("running",):
            state.status = "paused"
            state.checkpoints.append(
                {"at": utc_now(), "note": "auto-paused by recovery",
                 "stage": state.current_stage})
            self.save(state)
        return state


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="AI-DLC run state manager")
    ap.add_argument("--workspace", default=".")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init")
    p.add_argument("--mode", required=True, choices=sorted(EXECUTION_MODES))
    p.add_argument("--scope", default=None)
    p.add_argument("--run-id", default=None)

    sub.add_parser("status")
    sub.add_parser("recover")

    for name in ("pause", "resume", "fail", "complete", "checkpoint"):
        p = sub.add_parser(name)
        if name == "fail":
            p.add_argument("error")
        if name == "checkpoint":
            p.add_argument("note")

    p = sub.add_parser("start-stage")
    p.add_argument("slug")
    p = sub.add_parser("complete-stage")
    p.add_argument("slug")
    p.add_argument("--agent", default=None)
    p.add_argument("--artifact", action="append", default=[])
    p.add_argument("--consume", action="append", default=[])
    p = sub.add_parser("skip-stage")
    p.add_argument("slug")
    p.add_argument("--reason", required=True)
    p = sub.add_parser("gate")
    p.add_argument("slug")
    p.add_argument("decision", choices=["approved", "rejected", "override"])
    p.add_argument("--approver", default="operator")
    p.add_argument("--reason", default=None)

    args = ap.parse_args(argv)
    sm = StateManager(args.workspace)

    try:
        if args.cmd == "init":
            st = sm.create(args.mode, scope=args.scope, run_id=args.run_id)
            print(json.dumps(st.to_dict(), indent=2))
        elif args.cmd == "status":
            print(json.dumps(sm.load().to_dict(), indent=2))
        elif args.cmd == "recover":
            print(json.dumps(sm.recover().to_dict(), indent=2))
        elif args.cmd == "pause":
            sm.update(lambda s: s.pause()); print("paused")
        elif args.cmd == "resume":
            sm.update(lambda s: s.resume()); print("resumed")
        elif args.cmd == "fail":
            sm.update(lambda s: s.fail(args.error)); print("failed")
        elif args.cmd == "complete":
            sm.update(lambda s: s.complete()); print("completed")
        elif args.cmd == "checkpoint":
            cp = sm.update(lambda s: s.checkpoint(args.note)).checkpoints[-1]
            print(json.dumps(cp))
        elif args.cmd == "start-stage":
            sm.update(lambda s: s.start_stage(args.slug)); print(f"started {args.slug}")
        elif args.cmd == "complete-stage":
            def _c(s):
                if args.consume:
                    s.consume_artifacts(args.slug, args.consume)
                s.complete_stage(args.slug, artifacts=args.artifact, agent=args.agent)
            sm.update(_c); print(f"completed {args.slug}")
        elif args.cmd == "skip-stage":
            sm.update(lambda s: s.skip_stage(args.slug, args.reason)); print(f"skipped {args.slug}")
        elif args.cmd == "gate":
            def _g(s):
                s.record_gate(args.slug, args.decision, args.approver, args.reason)
                if args.decision in ("approved", "override") and s.current_stage == args.slug:
                    s.current_stage = None
                    s.status = "running"
            sm.update(_g); print(f"gate {args.decision}: {args.slug}")
        return 0
    except (InvalidTransition, FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
