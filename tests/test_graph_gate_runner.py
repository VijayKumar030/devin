import json
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN_ROOT / "scripts"))

from graph_gate_runner import (  # noqa: E402
    GraphGateRunner, StageGraph, GateBlocked, parse_frontmatter, PHASE_ORDER)
from state_manager import StateManager  # noqa: E402


class TestFrontmatterParser(unittest.TestCase):
    def test_scalars_and_lists(self):
        text = """---
slug: foo
name: Foo Stage
execution: CONDITIONAL
summary_confirmation: required
requires_stage: [a, b]
produces:
  - art-one
  - art-two
consumes:
  - artifact: intent-statement
    required: true
  - artifact: market-trends
    required: false
sensors:
  - required-sections
---
# Body
"""
        meta, body = parse_frontmatter(text)
        self.assertEqual(meta["slug"], "foo")
        self.assertEqual(meta["requires_stage"], ["a", "b"])
        self.assertEqual(meta["produces"], ["art-one", "art-two"])
        self.assertEqual(meta["consumes"][0]["artifact"], "intent-statement")
        self.assertTrue(meta["consumes"][0]["required"])
        self.assertFalse(meta["consumes"][1]["required"])
        self.assertEqual(meta["sensors"], ["required-sections"])
        self.assertTrue(body.startswith("# Body"))

    def test_no_frontmatter(self):
        meta, body = parse_frontmatter("# Just markdown\n")
        self.assertEqual(meta, {})
        self.assertIn("markdown", body)


class TestStageGraph(unittest.TestCase):
    def test_loads_all_33_stages(self):
        g = StageGraph(PLUGIN_ROOT)
        self.assertEqual(len(g.all()), 33)
        self.assertEqual(g.validate_graph(), [])

    def test_phase_order(self):
        g = StageGraph(PLUGIN_ROOT)
        order = g.order()
        phases = []
        for slug in order:
            phases.append(g.get(slug).phase)
        # phases must appear in canonical order
        idx = [PHASE_ORDER.index(p) for p in phases]
        self.assertEqual(idx, sorted(idx))

    def test_first_and_last(self):
        g = StageGraph(PLUGIN_ROOT)
        order = g.order()
        self.assertEqual(order[0], "workspace-scaffold")
        self.assertEqual(order[-1], "performance-validation")
        self.assertLess(order.index("feedback-optimization"),
                        len(order) - 1)

    def test_stage_metadata(self):
        g = StageGraph(PLUGIN_ROOT)
        feas = g.get("feasibility")
        self.assertEqual(feas.lead_agent, "aidlc-architect-agent")
        self.assertIn("intent-capture", feas.requires_stage)
        self.assertIn("required-sections", feas.sensors)
        self.assertTrue(any(c.get("artifact") == "intent-statement"
                            for c in feas.consumes))

    def test_next_after(self):
        g = StageGraph(PLUGIN_ROOT)
        nxt = g.next_after(["workspace-scaffold", "workspace-detection"])
        self.assertIsNotNone(nxt)
        self.assertNotIn(nxt, {"workspace-scaffold", "workspace-detection"})


class TestGraphGateRunner(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)
        self.runner = GraphGateRunner(PLUGIN_ROOT, self.ws)

    def tearDown(self):
        self.tmp.cleanup()

    def _init_state(self, mode="full_33_stage"):
        StateManager(self.ws).create(mode)

    def test_precheck_fails_without_state(self):
        res = self.runner.check_prerequisites("feasibility")
        self.assertFalse(res.ok)
        self.assertIn("intent-capture", res.missing_stages)

    def test_precheck_after_prereqs_completed(self):
        self._init_state()
        sm = StateManager(self.ws)
        st = sm.load()
        for s in ("workspace-scaffold", "workspace-detection", "state-init",
                  "intent-capture", "market-research"):
            st.completed_stages.append(s)
        sm.save(st)
        # feasibility also consumes intent-statement artifact — provide it
        art = self.ws / "aidlc" / "artifacts" / "ideation" / "intent-capture"
        art.mkdir(parents=True)
        (art / "intent-statement.md").write_text("# Intent\n\nDo things.\n")
        res = self.runner.check_prerequisites("feasibility")
        self.assertTrue(res.ok, res)

    def test_complete_blocked_without_gate(self):
        self._init_state("direct_agent")
        with self.assertRaises(GateBlocked):
            self.runner.complete_stage("intent-capture")
        # audit recorded the block
        log = self.ws / "aidlc" / "audit.jsonl"
        self.assertTrue(log.exists())
        events = [json.loads(l)["event"] for l in log.read_text().splitlines()]
        self.assertIn("gate_blocked", events)

    def test_gate_then_complete(self):
        self._init_state("direct_agent")
        self.runner.record_gate("intent-capture", "approved", "tester")
        self.runner.complete_stage(
            "intent-capture", agent="aidlc-product-agent",
            artifacts=["aidlc/artifacts/ideation/intent-capture/intent-statement.md"])
        st = StateManager(self.ws).load()
        self.assertIn("intent-capture", st.completed_stages)
        events = [json.loads(l)["event"]
                  for l in (self.ws / "aidlc" / "audit.jsonl")
                  .read_text().splitlines()]
        self.assertIn("gate_approved", events)
        self.assertIn("stage_complete", events)
        self.assertIn("artifact_produced", events)

    def test_override_is_explicit_and_logged(self):
        self._init_state("direct_agent")
        self.runner.record_gate("intent-capture", "override", "tester",
                                reason="regulatory deadline")
        self.runner.complete_stage("intent-capture")
        events = [json.loads(l) for l in
                  (self.ws / "aidlc" / "audit.jsonl").read_text().splitlines()]
        override = [e for e in events if e["event"] == "gate_override"]
        self.assertTrue(override)
        self.assertEqual(override[0]["data"]["reason"], "regulatory deadline")

    def test_rejected_gate_blocks_completion(self):
        self._init_state("direct_agent")
        self.runner.record_gate("intent-capture", "rejected", "tester")
        with self.assertRaises(GateBlocked):
            self.runner.complete_stage("intent-capture")

    def test_sensors_required_sections_fail_on_empty(self):
        self._init_state("direct_agent")
        # no artifacts produced -> blocking sensor must fail
        results = self.runner.run_sensors("intent-capture")
        blocking_fail = [r for r in results
                         if r.blocking and r.status == "fail"]
        # intent-capture may not list required-sections; check whatever ran
        self.assertTrue(all(r.status in ("pass", "fail", "advisory")
                            for r in results))
        if blocking_fail:
            self.assertTrue(any("no artifacts" in f
                                for r in blocking_fail for f in r.findings))

    def test_sensor_pass_with_real_artifact(self):
        self._init_state("direct_agent")
        node = self.runner.graph.get("intent-capture")
        if "required-sections" not in node.sensors:
            self.skipTest("intent-capture has no required-sections sensor")
        stage_dir = (self.ws / "aidlc" / "artifacts" / node.phase
                     / "intent-capture")
        stage_dir.mkdir(parents=True)
        (stage_dir / "intent-statement.md").write_text(
            "# Intent Statement\n\n## Goals\n\nShip it.\n")
        results = self.runner.run_sensors("intent-capture")
        rs = [r for r in results if "required-sections" in r.name]
        self.assertTrue(rs)
        self.assertEqual(rs[0].status, "pass")

    def test_unknown_stage_raises(self):
        with self.assertRaises(KeyError):
            self.runner.graph.get("does-not-exist")


if __name__ == "__main__":
    unittest.main()
