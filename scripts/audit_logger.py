"""Append-only audit trail for AI-DLC plugin runs.

Every stage start/completion, agent invocation, artifact handoff, sensor
result and gate decision is appended as one JSON line to
``<workspace>/aidlc/audit.jsonl``. The log is never rewritten or truncated by
this module; recovery tooling may only add entries.

CLI:
    python scripts/audit_logger.py --workspace . tail [-n 20]
    python scripts/audit_logger.py --workspace . verify
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

AUDIT_REL_PATH = Path("aidlc") / "audit.jsonl"

# Event types written by the plugin. Keep in sync with schemas/audit-event.schema.json.
EVENT_TYPES = {
    "run_start",
    "run_end",
    "run_pause",
    "run_resume",
    "run_recover",
    "stage_start",
    "stage_complete",
    "stage_fail",
    "stage_skip",
    "agent_invocation",
    "artifact_produced",
    "artifact_consumed",
    "sensor_result",
    "gate_blocked",
    "gate_approved",
    "gate_rejected",
    "gate_override",
    "checkpoint",
    "extension_event",
}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class AuditLogger:
    """Append-only JSONL audit logger."""

    def __init__(self, workspace: str | os.PathLike = ".", run_id: str | None = None):
        self.workspace = Path(workspace)
        self.path = self.workspace / AUDIT_REL_PATH
        self.run_id = run_id
        self._seq = 0
        if self.path.exists():
            # Resume sequence numbering after the last line so `seq` stays monotonic.
            try:
                with self.path.open("r", encoding="utf-8") as fh:
                    for line in fh:
                        line = line.strip()
                        if line:
                            try:
                                self._seq = max(self._seq, int(json.loads(line).get("seq", 0)))
                            except (ValueError, json.JSONDecodeError):
                                continue
            except OSError:
                pass

    def log(self, event_type: str, *, stage: str | None = None,
            agent: str | None = None, actor: str = "system",
            data: dict[str, Any] | None = None) -> dict[str, Any]:
        """Append one audit event. Returns the recorded event."""
        if event_type not in EVENT_TYPES:
            raise ValueError(f"unknown audit event type: {event_type!r}")
        self._seq += 1
        event = {
            "seq": self._seq,
            "ts": utc_now(),
            "event": event_type,
            "run_id": self.run_id,
            "stage": stage,
            "agent": agent,
            "actor": actor,
            "data": data or {},
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        return event

    # -- convenience recorders -------------------------------------------------
    def stage_start(self, stage: str, agent: str, **data):
        return self.log("stage_start", stage=stage, agent=agent, data=data)

    def stage_complete(self, stage: str, agent: str, artifacts: Iterable[str] = (), **data):
        return self.log("stage_complete", stage=stage, agent=agent,
                        data={"artifacts": list(artifacts), **data})

    def agent_invocation(self, agent: str, via: str, **data):
        return self.log("agent_invocation", agent=agent,
                        data={"via": via, **data})

    def artifact_handoff(self, stage: str, artifact: str, direction: str,
                         producer: str | None = None, consumer: str | None = None):
        return self.log(
            "artifact_produced" if direction == "produced" else "artifact_consumed",
            stage=stage,
            data={"artifact": artifact, "producer": producer, "consumer": consumer},
        )

    def sensor_result(self, stage: str, sensor: str, passed: bool,
                      blocking: bool, findings: list[str] | None = None):
        return self.log("sensor_result", stage=stage,
                        data={"sensor": sensor, "passed": passed,
                              "blocking": blocking, "findings": findings or []})

    def gate(self, stage: str, decision: str, approver: str | None = None,
             reason: str | None = None):
        """decision: approved | rejected | blocked | override"""
        event = {
            "approved": "gate_approved",
            "rejected": "gate_rejected",
            "blocked": "gate_blocked",
            "override": "gate_override",
        }.get(decision)
        if event is None:
            raise ValueError(f"unknown gate decision: {decision!r}")
        return self.log(event, stage=stage, actor=approver or "system",
                        data={"reason": reason})

    # -- readers ---------------------------------------------------------------
    def read_all(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        events = []
        with self.path.open("r", encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    events.append(json.loads(line))
        return events

    def verify(self) -> tuple[bool, str]:
        """Check the log parses and seq numbers are monotonic. Append-only means
        we never repair; we only report."""
        events = self.read_all()
        last = 0
        for i, ev in enumerate(events, 1):
            if ev.get("seq", 0) <= last:
                return False, f"non-monotonic seq at line {i}: {ev.get('seq')} <= {last}"
            last = ev["seq"]
            if "ts" not in ev or "event" not in ev:
                return False, f"malformed event at line {i}"
        return True, f"ok: {len(events)} events"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="AI-DLC append-only audit logger")
    ap.add_argument("--workspace", default=".", help="project workspace root")
    ap.add_argument("--run-id", default=None)
    sub = ap.add_subparsers(dest="cmd", required=True)
    tail = sub.add_parser("tail", help="print last N events")
    tail.add_argument("-n", type=int, default=20)
    sub.add_parser("verify", help="verify log integrity")
    args = ap.parse_args(argv)

    logger = AuditLogger(args.workspace, run_id=args.run_id)
    if args.cmd == "tail":
        for ev in logger.read_all()[-args.n:]:
            print(json.dumps(ev, ensure_ascii=False))
        return 0
    if args.cmd == "verify":
        ok, msg = logger.verify()
        print(msg)
        return 0 if ok else 1
    return 2


if __name__ == "__main__":
    sys.exit(main())
