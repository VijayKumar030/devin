# aidlc-plugin — agent instructions

- `agents/` and `aidlc-source/` are synced, read-only AI-DLC assets. Never edit them.
- New plugin behavior goes in `skills/`, `rules/`, `scripts/`, `schemas/` only.
- Enforcement lives in `scripts/` (state_manager, graph_gate_runner, audit_logger, adk_extension_host) — extend it there, not in prompt text.
- Zero rerouting: an explicitly invoked agent runs only its own `agents/aidlc-*.md`.
- Verify with `python scripts/graph_gate_runner.py --plugin-root . validate-graph` before committing.
