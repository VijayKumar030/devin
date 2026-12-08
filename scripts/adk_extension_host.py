"""Plug-and-play extension host for future ADK capabilities.

AI-DLC core files are immutable, so new capabilities are added *around* them
through this host. Extensions register callbacks for run/stage/gate/sensor
lifecycle events; the host dispatches events, isolates extension failures
(one bad extension never breaks a run), and records every dispatch to the
audit log.

Extension discovery (first match wins):
  1. ``<workspace>/aidlc/extensions/*.py``  — workspace-local extensions
  2. ``<plugin>/extensions/*.py``           — plugin-shipped extensions
  3. Programmatic ``ExtensionHost.register(name, callbacks)``

An extension module may define ``EXTENSION = {"name": ..., "hooks": {...}}``
or simply ``HOOKS = {...}``, where hooks is a dict of event name -> callable.

CLI:
    python scripts/adk_extension_host.py --plugin-root . --workspace . list
    python scripts/adk_extension_host.py --plugin-root . --workspace . emit stage_start '{"stage":"intent-capture"}'
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any, Callable

sys.path.insert(0, str(Path(__file__).resolve().parent))

EVENTS = [
    "run_start",
    "run_end",
    "stage_start",
    "stage_complete",
    "stage_fail",
    "gate_decision",
    "sensor_result",
    "artifact_produced",
    "artifact_consumed",
]

Hook = Callable[[dict[str, Any]], Any]


def _load_module(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ExtensionHost:
    """Discovers and dispatches to registered extensions."""

    def __init__(self, plugin_root: str | Path = ".", workspace: str | Path = ".",
                 audit=None):
        self.plugin_root = Path(plugin_root)
        self.workspace = Path(workspace)
        self.audit = audit
        self._extensions: dict[str, dict[str, Hook]] = {}
        self._errors: list[str] = []
        self.discover()

    # -- registration ----------------------------------------------------------
    def register(self, name: str, hooks: dict[str, Hook]) -> None:
        clean = {ev: fn for ev, fn in hooks.items() if ev in EVENTS and callable(fn)}
        ignored = sorted(set(hooks) - set(clean))
        if ignored:
            self._errors.append(f"{name}: ignored unknown/non-callable hooks {ignored}")
        self._extensions[name] = clean

    def discover(self) -> None:
        for base in (self.workspace / "aidlc" / "extensions",
                     self.plugin_root / "extensions"):
            if not base.is_dir():
                continue
            for f in sorted(base.glob("*.py")):
                if f.name.startswith("_"):
                    continue
                try:
                    mod = _load_module(f, f"aidlc_ext_{f.stem}")
                    meta = getattr(mod, "EXTENSION", None) or {}
                    name = meta.get("name", f.stem) if isinstance(meta, dict) else f.stem
                    hooks = meta.get("hooks") if isinstance(meta, dict) else None
                    hooks = hooks or getattr(mod, "HOOKS", {})
                    if isinstance(hooks, dict):
                        self.register(str(name), dict(hooks))
                except Exception as exc:  # noqa: BLE001 - isolate bad extensions
                    self._errors.append(f"{f}: failed to load: {exc}")

    # -- dispatch --------------------------------------------------------------
    def emit(self, event: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        """Dispatch an event to every extension subscribed to it.

        Returns {"delivered": [names], "errors": [names]}. Extension
        exceptions are captured, never raised.
        """
        if event not in EVENTS:
            raise ValueError(f"unknown extension event: {event!r}")
        payload = dict(payload or {})
        delivered, errors = [], []
        for name, hooks in self._extensions.items():
            fn = hooks.get(event)
            if fn is None:
                continue
            try:
                fn(payload)
                delivered.append(name)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{name}: {exc}")
                self._errors.append(f"{name}:{event}: {exc}")
        if self.audit is not None:
            try:
                self.audit.log("extension_event",
                               data={"event": event, "delivered": delivered,
                                     "errors": errors})
            except Exception:
                pass
        return {"delivered": delivered, "errors": errors}

    # -- convenience wrappers --------------------------------------------------
    def on_stage_start(self, stage: str, **kw):
        return self.emit("stage_start", {"stage": stage, **kw})

    def on_stage_complete(self, stage: str, artifacts: list[str] | None = None, **kw):
        return self.emit("stage_complete",
                         {"stage": stage, "artifacts": artifacts or [], **kw})

    def on_gate_decision(self, stage: str, decision: str, **kw):
        return self.emit("gate_decision",
                         {"stage": stage, "decision": decision, **kw})

    def on_sensor_result(self, stage: str, sensor: str, passed: bool, **kw):
        return self.emit("sensor_result",
                         {"stage": stage, "sensor": sensor, "passed": passed, **kw})

    def list_extensions(self) -> dict[str, Any]:
        return {
            "extensions": {n: sorted(h) for n, h in self._extensions.items()},
            "events": EVENTS,
            "errors": self._errors,
        }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="AI-DLC ADK extension host")
    ap.add_argument("--plugin-root", default=".")
    ap.add_argument("--workspace", default=".")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="list discovered extensions and hooks")
    p = sub.add_parser("emit", help="emit an event to extensions")
    p.add_argument("event", choices=EVENTS)
    p.add_argument("payload", nargs="?", default="{}")
    args = ap.parse_args(argv)

    host = ExtensionHost(args.plugin_root, args.workspace)
    if args.cmd == "list":
        print(json.dumps(host.list_extensions(), indent=2))
        return 0
    if args.cmd == "emit":
        try:
            payload = json.loads(args.payload)
        except json.JSONDecodeError as exc:
            print(f"error: invalid JSON payload: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(host.emit(args.event, payload), indent=2))
        return 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
