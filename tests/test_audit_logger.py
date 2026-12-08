import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from audit_logger import AuditLogger  # noqa: E402


class TestAuditLogger(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_append_and_read(self):
        log = AuditLogger(self.ws, run_id="r1")
        log.stage_start("intent-capture", "aidlc-product-agent")
        log.gate("intent-capture", "approved", approver="vk")
        events = log.read_all()
        self.assertEqual(len(events), 2)
        self.assertEqual(events[0]["event"], "stage_start")
        self.assertEqual(events[0]["run_id"], "r1")
        self.assertEqual(events[1]["event"], "gate_approved")
        self.assertEqual(events[1]["actor"], "vk")

    def test_seq_monotonic_across_instances(self):
        AuditLogger(self.ws).log("run_start")
        AuditLogger(self.ws).log("run_end")
        events = AuditLogger(self.ws).read_all()
        self.assertEqual([e["seq"] for e in events], [1, 2])

    def test_append_only_across_reopen(self):
        AuditLogger(self.ws).log("run_start")
        AuditLogger(self.ws).log("checkpoint")
        ok, msg = AuditLogger(self.ws).verify()
        self.assertTrue(ok, msg)
        self.assertIn("2 events", msg)

    def test_rejects_unknown_event(self):
        with self.assertRaises(ValueError):
            AuditLogger(self.ws).log("not_an_event")

    def test_gate_decisions(self):
        log = AuditLogger(self.ws)
        log.gate("s", "rejected")
        log.gate("s", "override", reason="time pressure")
        log.gate("s", "blocked")
        kinds = [e["event"] for e in log.read_all()]
        self.assertEqual(kinds, ["gate_rejected", "gate_override", "gate_blocked"])

    def test_sensor_result_recorded(self):
        log = AuditLogger(self.ws)
        log.sensor_result("build-and-test", "required-sections",
                          passed=False, blocking=True, findings=["empty file"])
        ev = log.read_all()[0]
        self.assertEqual(ev["event"], "sensor_result")
        self.assertFalse(ev["data"]["passed"])
        self.assertTrue(ev["data"]["blocking"])

    def test_agent_invocation(self):
        log = AuditLogger(self.ws)
        log.agent_invocation("aidlc-architect-agent", via="/architect-agent")
        ev = log.read_all()[0]
        self.assertEqual(ev["agent"], "aidlc-architect-agent")
        self.assertEqual(ev["data"]["via"], "/architect-agent")

    def test_artifact_handoff_directions(self):
        log = AuditLogger(self.ws)
        log.artifact_handoff("intent-capture", "intent-statement",
                             "produced", producer="aidlc-product-agent")
        log.artifact_handoff("feasibility", "intent-statement",
                             "consumed", consumer="aidlc-architect-agent")
        kinds = [e["event"] for e in log.read_all()]
        self.assertEqual(kinds, ["artifact_produced", "artifact_consumed"])

    def test_verify_detects_tampering(self):
        path = self.ws / "aidlc" / "audit.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text(
            json.dumps({"seq": 5, "ts": "t", "event": "run_start",
                        "data": {}}) + "\n" +
            json.dumps({"seq": 5, "ts": "t", "event": "run_end",
                        "data": {}}) + "\n")
        ok, msg = AuditLogger(self.ws).verify()
        self.assertFalse(ok)
        self.assertIn("non-monotonic", msg)

    def test_events_match_schema_enum(self):
        schema = json.loads(
            (Path(__file__).resolve().parents[1] / "schemas"
             / "audit-event.schema.json").read_text())
        allowed = set(schema["properties"]["event"]["enum"])
        for ev_type in ("stage_start", "gate_override", "sensor_result"):
            self.assertIn(ev_type, allowed)


if __name__ == "__main__":
    unittest.main()
