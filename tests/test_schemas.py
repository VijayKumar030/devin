import json
import sys
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN_ROOT / "scripts"))

from state_manager import StateManager  # noqa: E402
from audit_logger import AuditLogger  # noqa: E402

try:
    import jsonschema  # noqa: F401
    HAVE_JSONSCHEMA = True
except ImportError:
    HAVE_JSONSCHEMA = False

SCHEMAS = PLUGIN_ROOT / "schemas"


def _load(name):
    return json.loads((SCHEMAS / name).read_text())


class TestSchemaFiles(unittest.TestCase):
    def test_all_schemas_parse(self):
        for f in SCHEMAS.glob("*.json"):
            json.loads(f.read_text())  # raises if invalid

    @unittest.skipUnless(HAVE_JSONSCHEMA, "jsonschema not installed")
    def test_run_state_matches_schema(self):
        import jsonschema, tempfile
        from pathlib import Path as P
        schema = _load("run-state.schema.json")
        with tempfile.TemporaryDirectory() as td:
            sm = StateManager(P(td))
            st = sm.create("small_cr", scope="aidlc-mvp")
            st.start_stage("intent-capture")
            st.checkpoint("mid")
            sm.save(st)
            data = json.loads((P(td) / "aidlc" / "run-state.json").read_text())
            jsonschema.validate(data, schema)

    @unittest.skipUnless(HAVE_JSONSCHEMA, "jsonschema not installed")
    def test_audit_event_matches_schema(self):
        import jsonschema, tempfile
        from pathlib import Path as P
        schema = _load("audit-event.schema.json")
        with tempfile.TemporaryDirectory() as td:
            log = AuditLogger(P(td), run_id="r")
            log.stage_start("s", "a")
            log.gate("s", "approved")
            for ev in log.read_all():
                jsonschema.validate(ev, schema)

    def test_manual_required_keys_without_jsonschema(self):
        if HAVE_JSONSCHEMA:
            self.skipTest("jsonschema available; covered above")
        schema = _load("run-state.schema.json")
        self.assertIn("run_id", schema["required"])
        self.assertIn("status", schema["required"])
        audit = _load("audit-event.schema.json")
        self.assertIn("event", audit["required"])
        self.assertIn("seq", audit["required"])


if __name__ == "__main__":
    unittest.main()
