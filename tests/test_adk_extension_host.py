import json
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN_ROOT / "scripts"))

from adk_extension_host import ExtensionHost, EVENTS  # noqa: E402


class TestExtensionHost(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)
        self.plugin = Path(self.tmp.name) / "plugin"
        self.plugin.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def test_register_and_emit(self):
        host = ExtensionHost(self.plugin, self.ws)
        calls = []
        host.register("rec", {"stage_start": lambda p: calls.append(p)})
        out = host.emit("stage_start", {"stage": "intent-capture"})
        self.assertEqual(out["delivered"], ["rec"])
        self.assertEqual(calls[0]["stage"], "intent-capture")

    def test_unknown_event_rejected(self):
        host = ExtensionHost(self.plugin, self.ws)
        with self.assertRaises(ValueError):
            host.emit("bogus_event")

    def test_extension_failure_isolated(self):
        host = ExtensionHost(self.plugin, self.ws)
        good = []
        host.register("bad", {"stage_start": lambda p: 1 / 0})
        host.register("good", {"stage_start": lambda p: good.append(p)})
        out = host.emit("stage_start", {"stage": "x"})
        self.assertEqual(out["delivered"], ["good"])
        self.assertEqual(len(out["errors"]), 1)
        self.assertIn("bad", out["errors"][0])

    def test_workspace_extension_discovery(self):
        ext_dir = self.ws / "aidlc" / "extensions"
        ext_dir.mkdir(parents=True)
        (ext_dir / "my_ext.py").write_text(
            "HOOKS = {'stage_complete': lambda p: None}\n")
        host = ExtensionHost(self.plugin, self.ws)
        self.assertIn("my_ext", host._extensions)

    def test_bad_extension_does_not_crash(self):
        ext_dir = self.plugin / "extensions"
        ext_dir.mkdir(parents=True)
        (ext_dir / "broken.py").write_text("raise RuntimeError('boom')\n")
        host = ExtensionHost(self.plugin, self.ws)
        self.assertTrue(any("broken" in e for e in host._errors))

    def test_ext_metadata_name(self):
        ext_dir = self.plugin / "extensions"
        ext_dir.mkdir(parents=True)
        (ext_dir / "named.py").write_text(
            "EXTENSION = {'name': 'fancy', 'hooks': {}}\n")
        host = ExtensionHost(self.plugin, self.ws)
        self.assertIn("fancy", host._extensions)

    def test_convenience_wrappers(self):
        host = ExtensionHost(self.plugin, self.ws)
        seen = []
        host.register("w", {"gate_decision": lambda p: seen.append(p["decision"])})
        host.on_gate_decision("s", "approved")
        self.assertEqual(seen, ["approved"])

    def test_events_cover_lifecycle(self):
        for ev in ("run_start", "stage_start", "stage_complete",
                   "gate_decision", "sensor_result", "run_end"):
            self.assertIn(ev, EVENTS)

    def test_list_extensions(self):
        host = ExtensionHost(self.plugin, self.ws)
        host.register("x", {"stage_start": lambda p: None,
                            "not_an_event": lambda p: None})
        info = host.list_extensions()
        self.assertEqual(info["extensions"]["x"], ["stage_start"])
        self.assertTrue(any("ignored" in e for e in info["errors"]))


if __name__ == "__main__":
    unittest.main()
