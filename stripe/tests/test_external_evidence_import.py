import argparse
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
import recorder
import research


class ExternalEvidenceImportTests(unittest.TestCase):
    def setUp(self):
        self.original = (recorder.ROOT, recorder.STATE, recorder.EXPERIMENTS, recorder.CONFIG, recorder.ASSOCIATION_WAL)
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        self.root = root
        (root / "state").mkdir()
        (root / "experiments/EXP-034/requests").mkdir(parents=True)
        (root / "experiments/EXP-034/external-evidence").mkdir(parents=True)
        (root / "experiments/EXP-034/experiment.json").write_text(json.dumps({"id": "EXP-034", "hypothesis_id": "HYP-021", "lifecycle": "active"}), encoding="utf-8")
        (root / "experiments/EXP-034/journal.jsonl").write_text("", encoding="utf-8")
        (root / "source-burp.json").write_bytes(b'{"client_secret":"acs_test_x","nested":{"url":"https://example.test/a"}}\n')
        recorder.ROOT = root
        recorder.STATE = root / "state"
        recorder.EXPERIMENTS = root / "experiments"
        recorder.CONFIG = root / "config"
        recorder.ASSOCIATION_WAL = recorder.STATE / "association-wal"

    def tearDown(self):
        recorder.ROOT, recorder.STATE, recorder.EXPERIMENTS, recorder.CONFIG, recorder.ASSOCIATION_WAL = self.original
        self.temp.cleanup()

    def args(self):
        return argparse.Namespace(experiment="EXP-034", source="source-burp.json", label="account-session-claim", provenance="external_capture", captured_at="2026-10-01T00:00:00Z")

    def test_import_preserves_raw_bytes_and_provenance_without_request_record(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            recorder.import_external_evidence(self.args())
        folder = self.root / "experiments/EXP-034/external-evidence"
        raw = (folder / "EXT-001.raw").read_bytes()
        manifest = json.loads((folder / "EXT-001.json").read_text())
        self.assertEqual(raw, (self.root / "source-burp.json").read_bytes())
        self.assertEqual(manifest["provenance"], "external_capture")
        self.assertFalse(manifest["recorder_generated"])
        self.assertFalse(manifest["transmission_by_recorder"])
        self.assertIsNone(manifest["request_id"])
        self.assertEqual(manifest["raw_artifact"], "experiments/EXP-034/external-evidence/EXT-001.raw")
        self.assertEqual(list((self.root / "experiments/EXP-034/requests").glob("REQ-*.json")), [])
        experiment = json.loads((self.root / "experiments/EXP-034/experiment.json").read_text())
        self.assertEqual(experiment["external_evidence_records"], ["experiments/EXP-034/external-evidence/EXT-001.json"])
        self.assertIn("external_evidence_imported", (self.root / "experiments/EXP-034/journal.jsonl").read_text())
        self.assertNotIn("acs_test_x", output.getvalue())

    def test_resolution_reference_derivation_includes_validated_external_evidence(self):
        recorder.import_external_evidence(self.args())
        experiment_path=self.root/"experiments/EXP-034"
        experiment=json.loads((experiment_path/"experiment.json").read_text())
        targets,evidence=research.derive_experiment_references(experiment_path,experiment)
        self.assertIn("experiments/EXP-034/external-evidence/EXT-001.json", evidence)
        self.assertIn("experiments/EXP-034/external-evidence/EXT-001.raw", evidence)

    def test_reimport_same_capture_is_idempotent(self):
        recorder.import_external_evidence(self.args())
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            recorder.import_external_evidence(self.args())
        self.assertIn('"status": "already_imported"', output.getvalue())
        self.assertEqual(len(list((self.root / "experiments/EXP-034/external-evidence").glob("EXT-*.raw"))), 1)


if __name__ == "__main__":
    unittest.main()
