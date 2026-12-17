import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
import research


class HypothesisCreationTests(unittest.TestCase):
    def make_root(self):
        temp=tempfile.TemporaryDirectory()
        root=Path(temp.name)
        (root / "state").mkdir()
        (root / "notes").mkdir()
        hypotheses={
            "schema": "candidate-state/hypotheses/1",
            "status": "candidate_for_human_review",
            "hypotheses": [
                {"id": "HYP-018", "status": "OPEN"},
                {"id": "HYP-B-001", "status": "HISTORICAL_CONTAMINATED"},
            ],
        }
        (root / "state/hypotheses.json").write_text(json.dumps(hypotheses), encoding="utf-8")
        (root / "state/hypotheses.md").write_text("# Candidate hypothesis lifecycle\n\n## OPEN\n\n## CLOSED\n", encoding="utf-8")
        (root / "notes/research-log.md").write_text("# Research log\n", encoding="utf-8")
        return temp, root

    def test_allocates_next_numeric_id_and_persists_record(self):
        temp, root = self.make_root()
        self.addCleanup(temp.cleanup)
        created=research.create_hypothesis(root, "Can X happen?", "X boundary", "X should be rejected.")
        self.assertEqual(created["id"], "HYP-019")
        self.assertEqual(created["status"], "OPEN")
        self.assertEqual(created["confidence"], "low")
        self.assertEqual(created["experiment_ids"], [])
        self.assertEqual(created["relevant_objects"], [])
        self.assertEqual(created["evidence_references"], [])
        saved=json.loads((root / "state/hypotheses.json").read_text())
        self.assertEqual(saved["hypotheses"][-1], created)
        self.assertIn("HYP-019 — X boundary", (root / "state/hypotheses.md").read_text())
        self.assertIn("Created HYP-019 via the research CLI; status OPEN.", (root / "notes/research-log.md").read_text())

    def test_allocation_advances_without_overwriting_existing_records(self):
        temp, root = self.make_root()
        self.addCleanup(temp.cleanup)
        first=research.create_hypothesis(root, "Q1", "B1", "E1")
        second=research.create_hypothesis(root, "Q2", "B2", "E2")
        self.assertEqual((first["id"], second["id"]), ("HYP-019", "HYP-020"))
        saved=json.loads((root / "state/hypotheses.json").read_text())["hypotheses"]
        self.assertEqual([item["id"] for item in saved[:2]], ["HYP-018", "HYP-B-001"])


if __name__ == "__main__":
    unittest.main()
