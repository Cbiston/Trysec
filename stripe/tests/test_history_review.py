import contextlib
import hashlib
import importlib.util
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("coverage_cli", ROOT / "bin" / "coverage_cli.py")
coverage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(coverage)


class HistoricalReviewTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "config").mkdir()
        (self.root / "state").mkdir()
        (self.root / "reconstruction").mkdir()
        (self.root / "imports" / "fixture").mkdir(parents=True)
        shutil.copy(ROOT / "config" / "coverage-schema.json", self.root / "config" / "coverage-schema.json")
        (self.root / "state" / "hypotheses.json").write_text(json.dumps({"hypotheses": [
            {"id": "HYP-011", "confidence": "high", "status": "OPEN", "experiment_ids": ["LOG-020"]},
        ]}))
        coverage.init_coverage(self.root)
        self.groups = []
        self.reconstruction_artifacts = []
        self.state_experiments = []
        self.branches = []

    def tearDown(self):
        self.temp.cleanup()

    def add_log(self, log_id, title, evidence, *, classification="observation", grouping_confidence="medium", artifact_contexts=None, unresolved=None, conclusion=None):
        artifact_contexts = artifact_contexts or ["not_explicit"] * len(evidence)
        for index, (filename, context) in enumerate(zip(evidence, artifact_contexts), start=148):
            self.reconstruction_artifacts.append({
                "reconstruction_id": f"REC-EXP-{index}",
                "title": filename,
                "authentication_context": context,
                "http_results": ["200"],
                "evidence_files": [filename],
                "confidence": "low",
            })
            (self.root / "imports" / "fixture" / filename).write_text("offline fixture")
        self.groups.append({
            "proposed_experiment_id": log_id,
            "title": title,
            "member_evidence_files": evidence,
            "principals_tested": ["not_explicit"],
            "controls": ["control_fixture.json"],
            "confidence": grouping_confidence,
        })
        self.state_experiments.append({
            "id": log_id,
            "title": title,
            "classification": classification,
            "confidence": "high",
            "conclusion": conclusion,
            "authoritative_post_state": "fixture post-state",
        })
        self.branches.append({
            "branch": f"branch for {log_id}",
            "logical_experiments": [log_id],
            "unresolved_questions": unresolved or [],
            "classification": classification,
            "principals": ["not_explicit"],
            "confidence": "medium",
            "authoritative_post_state": "fixture post-state",
        })

    def write_sources(self):
        (self.root / "reconstruction" / "grouping-proposal.json").write_text(json.dumps({"groups": self.groups}))
        (self.root / "reconstruction" / "branch-audit.json").write_text(json.dumps({"branches": self.branches}))
        (self.root / "reconstruction" / "experiments.json").write_text(json.dumps({"experiments": self.reconstruction_artifacts}))
        (self.root / "state" / "experiments.json").write_text(json.dumps({"experiments": self.state_experiments}))

    def output(self, *args):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            coverage.history_main(self.root, list(args))
        return stream.getvalue()

    def test_not_explicit_artifacts_need_review_despite_high_grouping_and_hypothesis_confidence(self):
        self.add_log("LOG-020", "Post-payment controls", ["postpay_bt_c.txt", "postpay_bt_d.txt"], grouping_confidence="high", unresolved=["independent principal provenance unresolved"])
        self.write_sources()
        output = self.output("review", "LOG-020")
        self.assertIn("grouping confidence: high", output)
        self.assertIn("HYP-011 (confidence=high", output)
        self.assertIn("authentication_context=not_explicit", output)
        self.assertIn("review status: NEEDS_REVIEW", output)
        self.assertIn("independent principal provenance", output)
        self.assertIn("HYP-011", output)

    def test_contaminated_branch_is_contaminated(self):
        self.add_log("LOG-001", "Contaminated branch", ["contaminated.txt"], classification="historical_contaminated")
        self.write_sources()
        output = self.output("review", "--status", "CONTAMINATED")
        self.assertIn("LOG-001", output)
        self.assertIn("review status: CONTAMINATED", output)

    def test_p_as_d_is_not_independent_d(self):
        self.add_log("LOG-002", "Delegated platform control", ["delegated.txt"], artifact_contexts=["P_AS_D"], unresolved=[], conclusion="bounded observation")
        self.write_sources()
        output = self.output("show", "LOG-002")
        self.assertIn("authentication_context=P_AS_D", output)
        self.assertIn("delegated platform context, not independent D authentication", output)

    def test_filename_suffix_does_not_establish_principal(self):
        self.add_log("LOG-003", "Suffix hint only", ["capture_d.txt"], artifact_contexts=["not_explicit"])
        self.write_sources()
        output = self.output("show", "LOG-003")
        self.assertIn("review status: NEEDS_REVIEW", output)
        self.assertIn("filename suffixes are not accepted as provenance", output)

    def test_missing_evidence_is_insufficient(self):
        self.add_log("LOG-004", "Missing fixture", ["not_imported.txt"])
        (self.root / "imports" / "fixture" / "not_imported.txt").unlink()
        self.write_sources()
        output = self.output("show", "LOG-004")
        self.assertIn("review status: INSUFFICIENT", output)

    def test_ready_requires_explicit_artifact_provenance(self):
        self.add_log("LOG-005", "Explicit control", ["explicit.txt"], artifact_contexts=["D"], unresolved=[], conclusion="bounded observation")
        self.write_sources()
        output = self.output("show", "LOG-005")
        self.assertIn("review status: READY", output)

    def test_coverage_representation_is_explicit_only(self):
        self.add_log("LOG-006", "Title mentions account sessions", ["title_only.txt"], artifact_contexts=["D"], unresolved=[], conclusion="bounded observation")
        self.write_sources()
        state_path = self.root / "state" / "coverage.json"
        state = json.loads(state_path.read_text())
        sessions = next(item for item in state["surfaces"] if item["id"] == "account_sessions")
        sessions["hypothesis_ids"] = ["HYP-011"]
        state_path.write_text(json.dumps(state, indent=2) + "\n")
        output = self.output("show", "LOG-006")
        self.assertIn("coverage: not explicitly represented", output)

    def test_external_evidence_and_filters_are_deterministic(self):
        self.add_log("LOG-007", "External fixture", ["external.txt"], artifact_contexts=["D"], unresolved=[], conclusion="bounded observation")
        manifest = self.root / "experiments" / "EXP-034" / "external-evidence" / "EXT-001.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text(json.dumps({"id": "EXT-001", "raw_artifact": "experiments/EXP-034/external-evidence/EXT-001.raw"}))
        (self.root / "imports" / "fixture" / "EXT-001").write_text("offline external fixture")
        self.groups[-1]["member_evidence_files"] = ["EXT-001"]
        self.reconstruction_artifacts[-1]["evidence_files"] = ["EXT-001"]
        self.write_sources()
        first = self.output("review")
        second = self.output("review")
        self.assertEqual(first, second)
        ready = self.output("review", "--status", "READY")
        self.assertIn("LOG-007", ready)
        self.assertIn("evidence logical IDs: EXT-001", ready)

    def test_review_does_not_modify_coverage_or_reconstruction(self):
        self.add_log("LOG-008", "Read only", ["readonly.txt"])
        self.write_sources()
        tracked = [self.root / "state" / "coverage.json"] + sorted((self.root / "reconstruction").glob("*.json"))
        before = {path: hashlib.sha256(path.read_bytes()).digest() for path in tracked}
        self.output("review")
        after = {path: hashlib.sha256(path.read_bytes()).digest() for path in tracked}
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
