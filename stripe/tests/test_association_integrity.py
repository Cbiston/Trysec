import argparse
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
import recorder
import research


class AssociationIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.original = (recorder.ROOT, recorder.STATE, recorder.EXPERIMENTS, recorder.CONFIG, recorder.ASSOCIATION_WAL)

    def tearDown(self):
        recorder.ROOT, recorder.STATE, recorder.EXPERIMENTS, recorder.CONFIG, recorder.ASSOCIATION_WAL = self.original

    def make_root(self, experiment_ids=None):
        temp = tempfile.TemporaryDirectory()
        root = Path(temp.name)
        (root / "state").mkdir()
        (root / "experiments").mkdir()
        (root / "config").mkdir()
        hypotheses = [{"id": "HYP-021", "branch": "AccountSession", "status": "OPEN", "experiment_ids": [], "question": "Q", "expected_secure_behavior": "E", "confidence": "low", "relevant_objects": [], "evidence_references": [], "scope_note": "bounded"}]
        (root / "state/hypotheses.json").write_text(json.dumps({"schema": "candidate-state/hypotheses/1", "hypotheses": hypotheses}), encoding="utf-8")
        (root / "state/hypotheses.md").write_text("# Candidate hypothesis lifecycle\n\n## OPEN\n\n### HYP-021 — AccountSession\n\n- Question: Q\n- Experiments: none\n- Conclusion: Open; no conclusion has been drawn.\n- Confidence: low\n- Evidence: none\n\n## PAUSED\n\nNone recorded.\n\n## CLOSED\n\nNone recorded.\n\n## INCONCLUSIVE\n\nNone recorded.\n\n## HISTORICAL_CONTAMINATED\n\nNone recorded.\n", encoding="utf-8")
        (root / "state/current.json").write_text(json.dumps({"active_experiment": None, "active_hypothesis": None}), encoding="utf-8")
        (root / "state/experiments.json").write_text(json.dumps({"schema": "candidate-state/1", "experiments": [{"id": "LOG-001"}, {"id": "STANDALONE-24"}]}), encoding="utf-8")
        (root / "config/stripe.json").write_text(json.dumps({"api_version": "offline", "bug_bounty_handle": "offline"}), encoding="utf-8")
        return temp, root

    def patch_recorder(self, root):
        recorder.ROOT = root
        recorder.STATE = root / "state"
        recorder.EXPERIMENTS = root / "experiments"
        recorder.CONFIG = root / "config"
        recorder.ASSOCIATION_WAL = recorder.STATE / "association-wal"

    def test_start_writes_forward_and_reverse_association(self):
        temp, root = self.make_root(); self.addCleanup(temp.cleanup); self.patch_recorder(root)
        recorder.start(argparse.Namespace(hypothesis="HYP-021", title="offline",))
        experiment_files = list((root / "experiments").glob("EXP-*/experiment.json"))
        self.assertEqual(len(experiment_files), 1)
        exp = json.loads(experiment_files[0].read_text())
        hypotheses = json.loads((root / "state/hypotheses.json").read_text())
        self.assertEqual(exp["hypothesis_id"], "HYP-021")
        self.assertEqual(hypotheses["hypotheses"][0]["experiment_ids"], [exp["id"]])
        self.assertFalse((root / "state/association-wal" / (exp["id"] + ".json")).exists())

    def test_recovery_completes_pending_start_without_number_inference(self):
        temp, root = self.make_root(); self.addCleanup(temp.cleanup); self.patch_recorder(root)
        doc = {"id": "EXP-777", "hypothesis_id": "HYP-021", "title": "recovery", "branch": "AccountSession", "lifecycle": "active"}
        recorder.ASSOCIATION_WAL.mkdir()
        recorder.atomic_json(recorder.ASSOCIATION_WAL / "EXP-777.json", {"experiment_id": "EXP-777", "hypothesis_id": "HYP-021", "experiment": doc})
        recorder.recover_association_transactions()
        self.assertTrue((root / "experiments/EXP-777/experiment.json").exists())
        saved = json.loads((root / "state/hypotheses.json").read_text())
        self.assertEqual(saved["hypotheses"][0]["experiment_ids"], ["EXP-777"])
        self.assertFalse((root / "state/association-wal/EXP-777.json").exists())

    def test_migration_is_deterministic_idempotent_and_preserves_historical_ids(self):
        temp, root = self.make_root(); self.addCleanup(temp.cleanup)
        exp = root / "experiments/EXP-034"; exp.mkdir(parents=True)
        (exp / "experiment.json").write_text(json.dumps({"id": "EXP-034", "hypothesis_id": "HYP-021"}), encoding="utf-8")
        first = research.migrate_live_associations(root)
        json_after = (root / "state/hypotheses.json").read_bytes(); md_after = (root / "state/hypotheses.md").read_bytes()
        second = research.migrate_live_associations(root)
        self.assertEqual(first, [("EXP-034", "HYP-021")])
        self.assertEqual(second, [])
        self.assertEqual(json_after, (root / "state/hypotheses.json").read_bytes())
        self.assertEqual(md_after, (root / "state/hypotheses.md").read_bytes())
        self.assertEqual(json.loads((root / "state/experiments.json").read_text())["experiments"], [{"id": "LOG-001"}, {"id": "STANDALONE-24"}])

    def test_migration_rejects_unknown_explicit_hypothesis(self):
        temp, root = self.make_root(); self.addCleanup(temp.cleanup)
        exp = root / "experiments/EXP-999"; exp.mkdir(parents=True)
        (exp / "experiment.json").write_text(json.dumps({"id": "EXP-999", "hypothesis_id": "HYP-999"}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "unknown hypothesis"):
            research.migrate_live_associations(root)


if __name__ == "__main__":
    unittest.main()
