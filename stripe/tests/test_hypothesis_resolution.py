import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
import research


class HypothesisResolutionTests(unittest.TestCase):
    def make_root(self, lifecycle="completed"):
        temp=tempfile.TemporaryDirectory(); root=Path(temp.name)
        (root/"state").mkdir(); (root/"notes").mkdir(); exp=root/"experiments"/"EXP-032"; (exp/"requests").mkdir(parents=True)
        hypothesis={"id":"HYP-019","question":"Q","branch":"B","experiment_ids":[],"relevant_objects":[],"expected_secure_behavior":"E","status":"OPEN","confidence":"low","evidence_references":[],"scope_note":"bounded scope"}
        (root/"state/hypotheses.json").write_text(json.dumps({"schema":"candidate-state/hypotheses/1","hypotheses":[hypothesis]}), encoding="utf-8")
        (root/"state/hypotheses.md").write_text("# Candidate\n\n## OPEN\n\n### HYP-019 — B\n\n- Question: Q\n- Experiments: none\n- Conclusion: Open; no conclusion has been drawn.\n- Confidence: low\n- Evidence: none\n\n## CLOSED\n\n", encoding="utf-8")
        (root/"notes/research-log.md").write_text("# Research log\n", encoding="utf-8")
        experiment={"id":"EXP-032","hypothesis_id":"HYP-019","lifecycle":lifecycle,"target_objects":["evt_fixture"],"evidence_records":["experiments/EXP-032/responses/REQ-010.raw"],"conclusion":"Authoritative observation."}
        (exp/"experiment.json").write_text(json.dumps(experiment), encoding="utf-8")
        for request_id, state, missing in (("REQ-010","response_received",False),("REQ-011","interrupted",True)):
            request={"request_id":request_id,"state":state,"response_missing":missing,"path":"/v1/events/evt_fixture"}
            if not missing: request["response"]={"raw_artifact":f"experiments/EXP-032/responses/{request_id}.raw","derived_artifact":f"experiments/EXP-032/derived/{request_id}.sanitized.json"}
            (exp/"requests"/f"{request_id}.json").write_text(json.dumps(request), encoding="utf-8")
        return temp,root

    def test_resolves_completed_experiment_and_keeps_scope(self):
        temp,root=self.make_root(); self.addCleanup(temp.cleanup)
        h=research.resolve_hypothesis(root,"HYP-019","EXP-032","CLOSED","high","Scoped conclusion.")
        self.assertEqual(h["status"],"CLOSED"); self.assertEqual(h["experiment_ids"],["EXP-032"])
        self.assertEqual(h["scope_note"],"bounded scope")
        self.assertIn("evt_fixture",h["relevant_objects"])
        self.assertNotIn("REQ-011", " ".join(h["evidence_references"]))
        saved=json.loads((root/"state/hypotheses.json").read_text())["hypotheses"][0]
        markdown=(root/"state/hypotheses.md").read_text()
        self.assertEqual(saved,h); self.assertIn("## CLOSED\n\n### HYP-019",markdown); self.assertNotIn("## OPEN\n\n### HYP-019",markdown)

    def test_rejects_active_or_interrupted_experiment(self):
        for lifecycle in ("active","interrupted"):
            temp,root=self.make_root(lifecycle); self.addCleanup(temp.cleanup)
            with self.assertRaisesRegex(ValueError,"not completed"):
                research.resolve_hypothesis(root,"HYP-019","EXP-032","CLOSED","high","No")

    def test_rejects_mismatched_hypothesis_and_experiment(self):
        temp,root=self.make_root(); self.addCleanup(temp.cleanup)
        path=root/"experiments/EXP-032/experiment.json"
        experiment=json.loads(path.read_text()); experiment["hypothesis_id"]="HYP-021"; path.write_text(json.dumps(experiment))
        with self.assertRaisesRegex(ValueError,"belongs to HYP-021"):
            research.resolve_hypothesis(root,"HYP-019","EXP-032","CLOSED","high","No")

    def test_duplicate_association_is_not_duplicated(self):
        temp,root=self.make_root(); self.addCleanup(temp.cleanup)
        research.resolve_hypothesis(root,"HYP-019","EXP-032","CLOSED","high","One")
        h=research.resolve_hypothesis(root,"HYP-019","EXP-032","CLOSED","high","Two")
        self.assertEqual(h["experiment_ids"],["EXP-032"])
        self.assertEqual(h["evidence_references"].count("experiments/EXP-032/responses/REQ-010.raw"),1)


if __name__ == "__main__": unittest.main()
