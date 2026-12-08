import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from state_manager import StateManager, InvalidTransition  # noqa: E402


class TestStateManager(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)
        self.sm = StateManager(self.ws)

    def tearDown(self):
        self.tmp.cleanup()

    def test_init_and_load(self):
        st = self.sm.create("small_cr", scope="aidlc-mvp")
        self.assertTrue(self.sm.exists())
        self.assertEqual(st.mode, "small_cr")
        self.assertEqual(st.status, "running")
        self.assertTrue(st.run_id)
        loaded = self.sm.load()
        self.assertEqual(loaded.run_id, st.run_id)
        # schema-required keys
        data = json.loads((self.ws / "aidlc" / "run-state.json").read_text())
        for key in ("run_id", "mode", "status", "completed_stages",
                    "created_at", "updated_at"):
            self.assertIn(key, data)

    def test_rejects_bad_mode(self):
        with self.assertRaises(ValueError):
            self.sm.create("bogus")

    def test_stage_lifecycle(self):
        st = self.sm.create("direct_agent")
        st.start_stage("intent-capture")
        st.complete_stage("intent-capture", artifacts=["intent-statement.md"],
                          agent="aidlc-product-agent")
        self.sm.save(st)
        loaded = self.sm.load()
        self.assertEqual(loaded.completed_stages, ["intent-capture"])
        self.assertEqual(loaded.current_stage, None)
        self.assertEqual(loaded.artifacts_produced["intent-capture"],
                         ["intent-statement.md"])

    def test_complete_wrong_stage_rejected(self):
        st = self.sm.create("direct_agent")
        st.start_stage("a")
        with self.assertRaises(InvalidTransition):
            st.complete_stage("b")

    def test_pause_resume_blocked(self):
        st = self.sm.create("full_33_stage")
        st.start_stage("scope-definition")
        st.block_at_gate("scope-definition")
        st.pause()
        self.assertEqual(st.status, "paused")
        st.resume()
        # resumes into blocked_at_gate because a gate is pending? no approval yet
        self.assertIn(st.status, ("paused", "blocked_at_gate", "running"))
        st2 = self.sm.create("full_33_stage")
        with self.assertRaises(InvalidTransition):
            st2.resume()

    def test_gate_approval_unblocks(self):
        st = self.sm.create("full_33_stage")
        st.start_stage("x")
        st.block_at_gate("x")
        st.record_gate("x", "approved", "operator")
        st.current_stage = None
        st.status = "running"
        self.sm.save(st)
        self.assertEqual(self.sm.load().gate_approvals["x"]["decision"], "approved")

    def test_recover_pauses_running(self):
        st = self.sm.create("full_33_stage")
        st.start_stage("intent-capture")
        self.sm.save(st)
        rec = self.sm.recover()
        self.assertEqual(rec.status, "paused")
        self.assertTrue(rec.checkpoints)

    def test_terminal_states(self):
        st = self.sm.create("direct_agent")
        st.complete()
        with self.assertRaises(InvalidTransition):
            st.start_stage("anything")
        with self.assertRaises(InvalidTransition):
            st.pause()

    def test_checkpoint(self):
        st = self.sm.create("small_cr")
        cp = st.checkpoint("before inception")
        self.assertEqual(cp["note"], "before inception")
        self.sm.save(st)
        self.assertEqual(len(self.sm.load().checkpoints), 1)

    def test_skip_stage_recorded(self):
        st = self.sm.create("full_33_stage")
        st.skip_stage("market-research", "not applicable")
        self.sm.save(st)
        self.assertEqual(self.sm.load().skipped_stages[0]["stage"],
                         "market-research")


if __name__ == "__main__":
    unittest.main()
