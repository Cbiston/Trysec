import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
import observations
import research


class ObservationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        for name in ("state", "notes", "experiments/EXP-038/requests", "experiments/EXP-038/responses"):
            (self.root / name).mkdir(parents=True, exist_ok=True)
        hypotheses = {"schema": "candidate-state/hypotheses/1", "hypotheses": [
            {"id": "HYP-025", "question": "Original question", "branch": "Account root", "status": "OPEN", "experiment_ids": ["EXP-038"]},
            {"id": "HYP-024", "question": "Historical question", "branch": "Old", "status": "CLOSED"},
        ]}
        (self.root / "state/hypotheses.json").write_text(json.dumps(hypotheses), encoding="utf-8")
        (self.root / "state/hypotheses.md").write_text("# Candidate hypothesis lifecycle\n\n## OPEN\n\n### HYP-025 — Account root\n\n- Question: Original question\n\n## CLOSED\n", encoding="utf-8")
        (self.root / "notes/research-log.md").write_text("# Research log\n", encoding="utf-8")
        (self.root / "state/coverage.json").write_text(json.dumps({"status": "UNTESTED"}), encoding="utf-8")
        experiment = {"id": "EXP-038", "hypothesis_id": "HYP-025", "lifecycle": "active", "title": "Fixture matrix", "request_records": ["experiments/EXP-038/requests/REQ-031.json", "experiments/EXP-038/requests/REQ-034.json"]}
        (self.root / "experiments/EXP-038/experiment.json").write_text(json.dumps(experiment), encoding="utf-8")
        for request_id in ("REQ-031", "REQ-034"):
            raw = self.root / f"experiments/EXP-038/responses/{request_id}.raw"
            raw.write_text("{\"fabricated\":true}\n", encoding="utf-8")
            record = {"request_id": request_id, "state": "response_received", "response_missing": False,
                      "response": {"raw_artifact": str(raw.relative_to(self.root))}}
            (self.root / f"experiments/EXP-038/requests/{request_id}.json").write_text(json.dumps(record), encoding="utf-8")

    def tearDown(self):
        self.temp.cleanup()

    def create(self):
        return observations.create_observation(self.root, "EXP-038", "HYP-025", ["REQ-031", "REQ-034"], "interesting_difference", "Richer representation", "May be expected delegated behavior.")

    def test_creation_and_deterministic_multiple_evidence(self):
        first = self.create()
        second = self.create()
        self.assertEqual((first["id"], second["id"]), ("OBS-001", "OBS-002"))
        self.assertEqual(first["evidence_references"], ["REQ-031", "REQ-034"])
        self.assertIn("OBS-001", (self.root / "state/observations.md").read_text())

    def test_invalid_provenance_fails_closed(self):
        for experiment, hypothesis, evidence in (("EXP-999", "HYP-025", ["REQ-031"]), ("EXP-038", "HYP-999", ["REQ-031"]), ("EXP-038", "HYP-025", ["REQ-999"])):
            with self.subTest(experiment=experiment, hypothesis=hypothesis, evidence=evidence):
                with self.assertRaises(ValueError):
                    observations.create_observation(self.root, experiment, hypothesis, evidence, "x", "s", "i")

    def test_branch_provenance_back_reference_parent_and_allocator(self):
        observation = self.create()
        original = json.loads((self.root / "state/hypotheses.json").read_text())["hypotheses"][0]["question"]
        first = observations.branch_hypothesis(self.root, "HYP-025", observation["id"], "Derived question one")
        second = observations.branch_hypothesis(self.root, "HYP-025", observation["id"], "Derived question two")
        self.assertEqual((first["id"], second["id"]), ("HYP-025-A", "HYP-025-B"))
        self.assertEqual(first["derived_from_evidence"], ["REQ-031", "REQ-034"])
        saved = json.loads((self.root / "state/hypotheses.json").read_text())["hypotheses"]
        self.assertEqual(saved[0]["question"], original)
        self.assertEqual(research.next_hypothesis_id(saved), "HYP-026")
        obs = observations.load_observations(self.root)["observations"][0]
        self.assertEqual(obs["derived_hypothesis_ids"], ["HYP-025-A", "HYP-025-B"])
        self.assertEqual(json.loads((self.root / "state/coverage.json").read_text())["status"], "UNTESTED")

    def test_historical_state_without_observations_is_readable_and_tree_uses_metadata(self):
        self.assertEqual(observations.load_observations(self.root)["observations"], [])
        self.assertIn("HYP-025", observations.tree(self.root, "HYP-025"))

    def test_collision_and_wrong_parent_are_rejected(self):
        observation = self.create()
        observations.branch_hypothesis(self.root, "HYP-025", observation["id"], "Child")
        with self.assertRaises(ValueError):
            observations.branch_hypothesis(self.root, "HYP-024", observation["id"], "Wrong parent")

    def test_child_can_use_parent_evidence_with_explicit_inherited_provenance(self):
        parent_observation = self.create()
        child = observations.branch_hypothesis(self.root, "HYP-025", parent_observation["id"], "Narrowed question")
        child_observation = observations.create_observation(self.root, "EXP-038", child["id"], ["REQ-031", "REQ-034"], "interesting_difference", "Inherited detail", "Inherited interpretation")
        self.assertEqual(child_observation["direct_evidence_references"], [])
        self.assertEqual(child_observation["inherited_evidence_references"], ["REQ-031", "REQ-034"])
        self.assertTrue(all(item["kind"] == "inherited" and item["hypothesis_id"] == "HYP-025" for item in child_observation["evidence_provenance"]))
        experiment = json.loads((self.root / "experiments/EXP-038/experiment.json").read_text())
        self.assertEqual(experiment["hypothesis_id"], "HYP-025")
        self.assertEqual([p.name for p in (self.root / "experiments/EXP-038/requests").glob("REQ-*.json")], ["REQ-031.json", "REQ-034.json"])

    def test_grandchild_can_use_ancestor_evidence_through_recorded_chain(self):
        first = self.create()
        child = observations.branch_hypothesis(self.root, "HYP-025", first["id"], "Child question")
        second = observations.create_observation(self.root, "EXP-038", child["id"], ["REQ-031"], "interesting_difference", "Child detail", "Child interpretation")
        grandchild = observations.branch_hypothesis(self.root, child["id"], second["id"], "Grandchild question")
        result = observations.create_observation(self.root, "EXP-038", grandchild["id"], ["REQ-034"], "interesting_difference", "Grandchild detail", "Grandchild interpretation")
        self.assertEqual(result["inherited_evidence_references"], ["REQ-034"])
        self.assertEqual(result["evidence_provenance"][0]["hypothesis_id"], "HYP-025")

    def test_unrelated_experiment_and_fabricated_ancestry_are_rejected(self):
        other = self.root / "experiments/EXP-999"
        (other / "requests").mkdir(parents=True)
        (other / "responses").mkdir()
        (other / "experiment.json").write_text(json.dumps({"id": "EXP-999", "hypothesis_id": "HYP-024", "lifecycle": "active"}))
        raw = other / "responses/REQ-999.raw"; raw.write_text("{}\n")
        (other / "requests/REQ-999.json").write_text(json.dumps({"request_id": "REQ-999", "state": "response_received", "response_missing": False, "response": {"raw_artifact": str(raw.relative_to(self.root))}}))
        parent_observation = self.create()
        child = {"id": "HYP-025-X", "parent_id": "HYP-025", "derived_from_observation": parent_observation["id"], "derived_from_experiment": "EXP-038"}
        state_path = self.root / "state/hypotheses.json"
        state = json.loads(state_path.read_text()); state["hypotheses"].append(child); state_path.write_text(json.dumps(state))
        with self.assertRaisesRegex(ValueError, "no valid ancestor derivation"):
            observations.evidence_provenance(self.root, "EXP-999", "HYP-025-X", ["REQ-999"])
        fabricated = {"id": "HYP-025-Y", "parent_id": "HYP-025", "derived_from_observation": "OBS-999", "derived_from_experiment": "EXP-038"}
        state["hypotheses"].append(fabricated); state_path.write_text(json.dumps(state))
        with self.assertRaisesRegex(ValueError, "unknown derivation observation"):
            observations.evidence_provenance(self.root, "EXP-038", "HYP-025-Y", ["REQ-031"])

    def test_inherited_evidence_must_exist_on_referenced_experiment(self):
        parent_observation = self.create()
        child = observations.branch_hypothesis(self.root, "HYP-025", parent_observation["id"], "Narrowed question")
        with self.assertRaisesRegex(ValueError, "REQ-999"):
            observations.create_observation(self.root, "EXP-038", child["id"], ["REQ-999"], "x", "s", "i")

    def test_cycle_safe_ancestry_traversal(self):
        state_path = self.root / "state/hypotheses.json"
        state = json.loads(state_path.read_text())
        state["hypotheses"].extend([
            {"id": "HYP-CYCLE-A", "parent_id": "HYP-CYCLE-B", "derived_from_observation": "OBS-CYCLE-B", "derived_from_experiment": "EXP-038"},
            {"id": "HYP-CYCLE-B", "parent_id": "HYP-CYCLE-A", "derived_from_observation": "OBS-CYCLE-A", "derived_from_experiment": "EXP-038"},
        ])
        state_path.write_text(json.dumps(state))
        observations_path = self.root / "state/observations.json"
        observations_path.write_text(json.dumps({"observations": [
            {"id": "OBS-CYCLE-A", "hypothesis_id": "HYP-CYCLE-A", "experiment_id": "EXP-038"},
            {"id": "OBS-CYCLE-B", "hypothesis_id": "HYP-CYCLE-B", "experiment_id": "EXP-038"},
        ]}))
        with self.assertRaisesRegex(ValueError, "cycle detected"):
            observations.evidence_provenance(self.root, "EXP-038", "HYP-CYCLE-A", ["REQ-031"])

    def test_show_root_and_direct_experiment_is_read_only(self):
        before = {name: hashlib.sha256((self.root / name).read_bytes()).digest() for name in ("state/hypotheses.json", "state/observations.json") if (self.root / name).exists()}
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            observations.show_hypothesis(self.root, "HYP-025")
        self.assertIn("Hypothesis: HYP-025", output.getvalue())
        self.assertIn("Direct experiments: EXP-038", output.getvalue())
        after = {name: hashlib.sha256((self.root / name).read_bytes()).digest() for name in before}
        self.assertEqual(before, after)

    def test_show_first_level_inherited_provenance_and_nested_lineage(self):
        first = self.create()
        child = observations.branch_hypothesis(self.root, "HYP-025", first["id"], "Child question")
        child_observation = observations.create_observation(self.root, "EXP-038", child["id"], ["REQ-031"], "interesting_difference", "Child detail", "Interpretation")
        grandchild = observations.branch_hypothesis(self.root, child["id"], child_observation["id"], "Grandchild question")
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            observations.show_hypothesis(self.root, grandchild["id"])
        rendered = output.getvalue()
        self.assertIn(f"Hypothesis: {grandchild['id']}", rendered)
        self.assertIn("Parent hypothesis: HYP-025-A", rendered)
        self.assertIn("Inherited/ancestor experiments: EXP-038", rendered)
        self.assertIn("-> OBS-001", rendered)

    def test_show_resolved_unknown_and_malformed_hypotheses(self):
        state_path = self.root / "state/hypotheses.json"
        state = json.loads(state_path.read_text())
        state["hypotheses"][0].update({"status": "CLOSED", "conclusion": "Bounded fixture conclusion", "resolved_at": "2026-10-02T00:00:00Z"})
        state_path.write_text(json.dumps(state))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            observations.show_hypothesis(self.root, "HYP-025")
        self.assertIn("Status: CLOSED", output.getvalue())
        self.assertIn("Resolved: 2026-10-02T00:00:00Z", output.getvalue())
        with self.assertRaisesRegex(ValueError, "unknown hypothesis"):
            observations.show_hypothesis(self.root, "HYP-999")
        with self.assertRaisesRegex(ValueError, "malformed hypothesis ID"):
            observations.show_hypothesis(self.root, "not-a-hypothesis")

    def test_show_rejects_broken_provenance_and_cycles(self):
        first = self.create()
        state_path = self.root / "state/hypotheses.json"
        state = json.loads(state_path.read_text())
        state["hypotheses"].append({"id": "HYP-025-B", "parent_id": "HYP-404", "derived_from_observation": first["id"], "derived_from_experiment": "EXP-038", "question": "broken"})
        state_path.write_text(json.dumps(state))
        with self.assertRaisesRegex(ValueError, "unknown parent hypothesis"):
            observations.show_hypothesis(self.root, "HYP-025-B")

        state = json.loads(state_path.read_text())
        state["hypotheses"] = [item for item in state["hypotheses"] if item["id"] != "HYP-025-B"]
        state["hypotheses"].extend([
            {"id": "HYP-CYCLE-A", "parent_id": "HYP-CYCLE-B", "derived_from_observation": "OBS-CYCLE-B", "derived_from_experiment": "EXP-038"},
            {"id": "HYP-CYCLE-B", "parent_id": "HYP-CYCLE-A", "derived_from_observation": "OBS-CYCLE-A", "derived_from_experiment": "EXP-038"},
        ])
        state_path.write_text(json.dumps(state))
        (self.root / "state/observations.json").write_text(json.dumps({"observations": [
            {"id": "OBS-CYCLE-A", "hypothesis_id": "HYP-CYCLE-A", "experiment_id": "EXP-038"},
            {"id": "OBS-CYCLE-B", "hypothesis_id": "HYP-CYCLE-B", "experiment_id": "EXP-038"},
        ]}))
        with self.assertRaisesRegex(ValueError, "cycle detected"):
            observations.show_hypothesis(self.root, "HYP-CYCLE-A")

    def test_tree_descends_through_direct_experiment_and_nested_child(self):
        first = self.create()
        child = observations.branch_hypothesis(self.root, "HYP-025", first["id"], "Child question")
        exp = self.root / "experiments/EXP-039"
        (exp / "requests").mkdir(parents=True); (exp / "responses").mkdir()
        (exp / "experiment.json").write_text(json.dumps({"id": "EXP-039", "hypothesis_id": child["id"], "lifecycle": "active"}))
        raw = exp / "responses/REQ-039.raw"; raw.write_text("{}\n")
        (exp / "requests/REQ-039.json").write_text(json.dumps({"request_id": "REQ-039", "state": "response_received", "response_missing": False, "response": {"raw_artifact": str(raw.relative_to(self.root))}}))
        direct = observations.create_observation(self.root, "EXP-039", child["id"], ["REQ-039"], "interesting_difference", "Direct child observation", "Interpretation")
        grandchild = observations.branch_hypothesis(self.root, child["id"], direct["id"], "Grandchild question")
        rendered = observations.tree(self.root, "HYP-025")
        self.assertIn("EXP-039 [ACTIVE] (direct)", rendered)
        self.assertIn(direct["id"], rendered)
        self.assertIn(grandchild["id"], rendered)


if __name__ == "__main__":
    unittest.main()
