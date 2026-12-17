import contextlib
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


class CoverageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "config").mkdir()
        (self.root / "state").mkdir()
        shutil.copy(ROOT / "config" / "coverage-schema.json", self.root / "config" / "coverage-schema.json")
        (self.root / "state" / "hypotheses.json").write_text(json.dumps({"hypotheses": [
            {"id": "HYP-001", "experiment_ids": []},
            {"id": "HYP-002", "experiment_ids": []},
        ]}))
        (self.root / "experiments" / "EXP-001").mkdir(parents=True)
        (self.root / "experiments" / "EXP-001" / "experiment.json").write_text(json.dumps({
            "id": "EXP-001", "hypothesis_id": "HYP-001", "lifecycle": "completed",
            "evidence_records": ["evidence/fixture.raw"],
        }))
        (self.root / "evidence").mkdir()
        (self.root / "evidence" / "fixture.raw").write_bytes(b"offline fixture")

    def tearDown(self):
        self.temp.cleanup()

    def run_cli(self, *args):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            coverage.main(self.root, list(args))
        return output.getvalue()

    def init(self):
        self.run_cli("init")

    def test_init_is_explicit_and_populates_un_tested_taxonomy(self):
        # Kept as a separate assertion so initialization cannot silently become a no-op.
        self.init()
        state = json.loads((self.root / "state" / "coverage.json").read_text())
        self.assertEqual(state["schema"], "research-coverage/1")
        self.assertGreater(len(state["surfaces"]), 10)
        self.assertTrue(all(item["status"] == "UNTESTED" for item in state["surfaces"]))

    def test_duplicate_surface_rejected(self):
        self.init()
        with self.assertRaisesRegex(ValueError, "already exists"):
            coverage.add_surface(self.root, type("Args", (), {"surface": "accounts", "title": None, "description": None})())

    def test_add_target_initializes_complete_schema_and_derives_parent_status(self):
        self.init()
        path = self.root / "state/coverage.json"
        state = json.loads(path.read_text())
        surface = next(item for item in state["surfaces"] if item["id"] == "accounts")
        for target in surface["targets"]:
            target["status"] = "TESTED"
        surface["status"] = "TESTED"
        existing = json.loads(json.dumps(surface["targets"]))
        path.write_text(json.dumps(state, indent=2) + "\n")
        output = self.run_cli("add-target", "accounts", "--id", "account_configurations", "--title", "Account configuration boundaries")
        self.assertEqual(output.strip(), "account_configurations")
        saved = json.loads(path.read_text())
        surface = next(item for item in saved["surfaces"] if item["id"] == "accounts")
        target = next(item for item in surface["targets"] if item["id"] == "account_configurations")
        self.assertEqual(target, {
            "id": "account_configurations",
            "title": "Account configuration boundaries",
            "status": "UNTESTED",
            "dimensions": {name: [] for name in coverage.DIMENSION_NAMES},
            "tested_paths": [], "untested_paths": [], "deferred_paths": [],
            "hypothesis_ids": [], "experiment_ids": [], "evidence_references": [],
            "gap_ids": [], "coverage_gaps": [],
        })
        self.assertEqual(surface["status"], "PARTIAL")
        self.assertEqual(surface["targets"][:len(existing)], existing)

    def _new_empty_target(self):
        state_path = self.root / "state/coverage.json"
        if state_path.exists():
            state_path.unlink()
        self.init()
        self.run_cli("add-target", "accounts", "--id", "obsolete_target", "--title", "Obsolete target")
        path = self.root / "state/coverage.json"
        state = json.loads(path.read_text())
        surface = next(item for item in state["surfaces"] if item["id"] == "accounts")
        surface["status"] = "PARTIAL"
        path.write_text(json.dumps(state, indent=2) + "\n")
        return path

    def test_remove_target_removes_only_empty_target_and_recalculates_parent(self):
        path = self._new_empty_target()
        before = json.loads(path.read_text())
        before_surface = next(item for item in before["surfaces"] if item["id"] == "accounts")
        before_targets = [item for item in before_surface["targets"] if item["id"] != "obsolete_target"]
        output = self.run_cli("remove-target", "accounts", "--id", "obsolete_target")
        self.assertEqual(output.strip(), "obsolete_target")
        after = json.loads(path.read_text())
        after_surface = next(item for item in after["surfaces"] if item["id"] == "accounts")
        self.assertEqual(after_surface["targets"], before_targets)
        self.assertEqual(after_surface["status"], "UNTESTED")

    def test_remove_target_refuses_any_research_state_without_writing(self):
        fields = (
            ("evidence_references", ["evidence/fixture.raw"]),
            ("hypothesis_ids", ["HYP-001"]),
            ("experiment_ids", ["EXP-001"]),
            ("gap_ids", ["GAP-001"]),
            ("coverage_gaps", [{"id": "GAP-001"}]),
            ("tested_paths", ["tested path"]),
            ("untested_paths", ["untested path"]),
            ("deferred_paths", ["deferred path"]),
            ("dimensions", {"operations": ["read"]}),
        )
        for field, value in fields:
            with self.subTest(field=field):
                path = self._new_empty_target()
                state = json.loads(path.read_text())
                target = next(item for item in next(item for item in state["surfaces"] if item["id"] == "accounts")["targets"] if item["id"] == "obsolete_target")
                target[field] = value
                path.write_text(json.dumps(state, indent=2) + "\n")
                before = path.read_bytes()
                with self.assertRaisesRegex(SystemExit, f"non-empty {field}"):
                    self.run_cli("remove-target", "accounts", "--id", "obsolete_target")
                self.assertEqual(path.read_bytes(), before)

    def test_remove_target_refuses_non_empty_other_state_field(self):
        path = self._new_empty_target()
        state = json.loads(path.read_text())
        target = next(item for item in next(item for item in state["surfaces"] if item["id"] == "accounts")["targets"] if item["id"] == "obsolete_target")
        target["research_note"] = "linked state"
        path.write_text(json.dumps(state, indent=2) + "\n")
        before = path.read_bytes()
        with self.assertRaisesRegex(SystemExit, "unsupported state field"):
            self.run_cli("remove-target", "accounts", "--id", "obsolete_target")
        self.assertEqual(path.read_bytes(), before)

    def test_remove_target_rejects_unknown_surface_and_target_without_writing(self):
        path = self._new_empty_target()
        before = path.read_bytes()
        with self.assertRaisesRegex(SystemExit, "unknown coverage surface"):
            self.run_cli("remove-target", "missing", "--id", "obsolete_target")
        self.assertEqual(path.read_bytes(), before)
        with self.assertRaisesRegex(SystemExit, "unknown target"):
            self.run_cli("remove-target", "accounts", "--id", "missing_target")
        self.assertEqual(path.read_bytes(), before)

    def test_add_target_rejects_unknown_surface_duplicate_and_invalid_id_atomically(self):
        self.init()
        path = self.root / "state/coverage.json"
        for args, message in (
            (("missing", "new_target", "New"), "unknown coverage surface"),
            (("accounts", "account_root_retrieval", "Duplicate"), "target already exists"),
            (("accounts", "Account-Configurations", "Invalid"), "invalid target identifier"),
            (("accounts", "_invalid", "Invalid"), "invalid target identifier"),
        ):
            before = path.read_bytes()
            with self.assertRaisesRegex(ValueError, message):
                coverage.add_target(self.root, type("Args", (), {"surface": args[0], "target_id": args[1], "title": args[2]})())
            self.assertEqual(path.read_bytes(), before)

    def test_add_target_empty_title_fails_without_partial_write(self):
        self.init()
        path = self.root / "state/coverage.json"
        before = path.read_bytes()
        with self.assertRaisesRegex(ValueError, "title"):
            coverage.add_target(self.root, type("Args", (), {"surface": "accounts", "target_id": "account_configurations", "title": "  "})())
        self.assertEqual(path.read_bytes(), before)

    def test_status_transition_and_invalid_status(self):
        self.init()
        with self.assertRaisesRegex(ValueError, "require a hypothesis"):
            coverage.update_coverage(self.root, type("Args", (), {
                "surface": "accounts", "target": None, "status": "TESTED",
                "hypothesis": [], "experiment": [], "evidence": [],
                "operations": [], "principals": [], "mechanisms": [], "relationships": [],
                "tested_path": [], "untested_path": [], "deferred_path": [],
            })())
        with self.assertRaisesRegex(ValueError, "invalid coverage status"):
            coverage.validate_status_transition("TESTED", "UNTESTED")

    def test_sequential_gap_ids_close_and_defer(self):
        self.init()
        args = type("Args", (), {"surface": "accounts", "target": "account_root_retrieval", "title": "Root field boundary", "description": "A gap", "priority": "high", "reason": "Not tested", "dimensions": None, "prerequisite": [], "discovered_by": "manual", "hypothesis": [], "experiment": [], "evidence": []})()
        first = coverage.create_gap(self.root, args)
        second = coverage.create_gap(self.root, args)
        self.assertEqual((first["id"], second["id"]), ("GAP-001", "GAP-002"))
        close_args = type("Args", (), {"gap": "GAP-001", "reason": "Covered by completed experiment", "hypothesis": ["HYP-001"], "experiment": ["EXP-001"], "evidence": ["evidence/fixture.raw"]})()
        self.assertEqual(coverage.close_gap(self.root, close_args, "CLOSED")["status"], "CLOSED")
        defer_args = type("Args", (), {"gap": "GAP-002", "reason": "Capability setup required", "hypothesis": [], "experiment": [], "evidence": []})()
        self.assertEqual(coverage.close_gap(self.root, defer_args, "DEFERRED")["status"], "DEFERRED")

    def test_invalid_hypothesis_and_experiment_references_rejected(self):
        self.init()
        args = type("Args", (), {"surface": "accounts", "target": "account_root_retrieval", "title": "Gap", "description": "Gap", "priority": "low", "reason": "Review", "dimensions": None, "prerequisite": [], "discovered_by": "manual", "hypothesis": ["HYP-999"], "experiment": [], "evidence": []})()
        with self.assertRaisesRegex(ValueError, "unknown hypothesis"):
            coverage.create_gap(self.root, args)
        args.hypothesis = []
        args.experiment = ["EXP-999"]
        with self.assertRaisesRegex(ValueError, "unknown experiment"):
            coverage.create_gap(self.root, args)

    def test_partial_surface_with_open_gap(self):
        self.init()
        gap_args = type("Args", (), {"surface": "account_links", "target": "account_link_browser_binding", "title": "Browser binding", "description": "Not tested", "priority": "high", "reason": "No browser capture", "dimensions": None, "prerequisite": [], "discovered_by": "coverage-review", "hypothesis": [], "experiment": [], "evidence": []})()
        gap = coverage.create_gap(self.root, gap_args)
        update = type("Args", (), {
            "surface": "account_links", "target": "account_link_creation_principal", "status": "PARTIAL",
            "hypothesis": ["HYP-001"], "experiment": ["EXP-001"], "evidence": ["evidence/fixture.raw"],
            "operations": ["create"], "principals": ["P", "D", "C_TO_D"], "mechanisms": ["API key"], "relationships": ["platform"],
            "tested_path": ["creation principal/account relationship"], "untested_path": ["browser flow"], "deferred_path": [],
        })()
        target = coverage.update_coverage(self.root, update)
        self.assertEqual(target["status"], "PARTIAL")
        self.assertEqual(gap["status"], "OPEN")

    def test_update_accepts_configured_principal_r(self):
        self.init()
        update = type("Args", (), {
            "surface": "accounts", "target": "account_root_retrieval", "status": "PARTIAL",
            "hypothesis": ["HYP-001"], "experiment": ["EXP-001"], "evidence": ["evidence/fixture.raw"],
            "operations": ["read"], "principals": ["R"], "mechanisms": ["API key"], "relationships": ["owner"],
            "tested_path": ["R account visibility"], "untested_path": [], "deferred_path": [],
        })()
        target = coverage.update_coverage(self.root, update)
        self.assertEqual(target["dimensions"]["principals"], ["R"])

    def test_normalized_principal_and_relationship_vocabularies_are_strict(self):
        self.init()
        schema = json.loads((self.root / "config" / "coverage-schema.json").read_text())
        update_base = {
            "surface": "transfers", "target": "transfer_retrieval", "status": "PARTIAL",
            "hypothesis": ["HYP-001"], "experiment": ["EXP-001"], "evidence": ["evidence/fixture.raw"],
            "operations": ["read"], "mechanisms": ["API key"],
            "tested_path": ["normalized relationship taxonomy"], "untested_path": [], "deferred_path": [],
        }
        accepted = type("Args", (), dict(
            update_base,
            principals=schema["dimensions"]["principals"],
            relationships=schema["dimensions"]["relationships"],
        ))()
        target = coverage.update_coverage(self.root, accepted)
        self.assertEqual(set(target["dimensions"]["principals"]), set(schema["dimensions"]["principals"]))
        self.assertEqual(set(target["dimensions"]["relationships"]), set(schema["dimensions"]["relationships"]))
        self.assertIn("R", target["dimensions"]["principals"])
        self.assertIn("destination/recipient", target["dimensions"]["relationships"])

        for field, value in (("principals", "future-principal"), ("relationships", "future-relationship")):
            invalid = type("Args", (), dict(
                update_base,
                principals=["R"] if field == "principals" else [],
                relationships=["owner"] if field == "relationships" else [],
            ))()
            getattr(invalid, field).append(value)
            with self.assertRaisesRegex(ValueError, f"invalid {field}"):
                coverage.update_coverage(self.root, invalid)

    def test_surface_status_aggregation_all_tested_is_tested(self):
        surface = {"id": "fixture", "status": "UNTESTED", "targets": [{"status": "TESTED"}, {"status": "TESTED"}]}
        self.assertEqual(coverage.derive_surface_status(surface, []), "TESTED")

    def test_surface_status_aggregation_mixed_tested_and_untested_is_partial(self):
        surface = {"id": "fixture", "status": "UNTESTED", "targets": [{"status": "TESTED"}, {"status": "UNTESTED"}]}
        self.assertEqual(coverage.derive_surface_status(surface, []), "PARTIAL")

    def test_surface_status_aggregation_all_untested_is_untested(self):
        surface = {"id": "fixture", "status": "PARTIAL", "targets": [{"status": "UNTESTED"}, {"status": "UNTESTED"}]}
        self.assertEqual(coverage.derive_surface_status(surface, []), "UNTESTED")

    def test_surface_status_aggregation_preserves_deferred_and_not_applicable(self):
        deferred = {"id": "fixture", "targets": [{"status": "TESTED"}, {"status": "DEFERRED"}]}
        not_applicable = {"id": "fixture", "targets": [{"status": "NOT_APPLICABLE"}, {"status": "NOT_APPLICABLE"}]}
        self.assertEqual(coverage.derive_surface_status(deferred, []), "DEFERRED")
        self.assertEqual(coverage.derive_surface_status(not_applicable, []), "NOT_APPLICABLE")

    def test_update_target_recalculates_parent_without_widening_claims(self):
        self.init()
        state_path = self.root / "state" / "coverage.json"
        state = json.loads(state_path.read_text())
        surface = next(item for item in state["surfaces"] if item["id"] == "account_sessions")
        surface["hypothesis_ids"] = ["HYP-parent"]
        surface["experiment_ids"] = ["EXP-parent"]
        surface["evidence_references"] = ["REQ-parent"]
        surface["tested_paths"] = ["parent claim"]
        state_path.write_text(json.dumps(state, indent=2) + "\n")
        common = {"surface": "account_sessions", "status": "TESTED", "hypothesis": ["HYP-001"], "experiment": ["EXP-001"], "evidence": ["evidence/fixture.raw"], "operations": [], "principals": [], "mechanisms": [], "relationships": [], "tested_path": ["target claim"], "untested_path": [], "deferred_path": []}
        for target_id in ("account_session_audience_binding", "account_session_component_permission", "account_session_component_lifecycle"):
            coverage.update_coverage(self.root, type("Args", (), dict(common, target=target_id))())
        state = json.loads(state_path.read_text())
        surface = next(item for item in state["surfaces"] if item["id"] == "account_sessions")
        self.assertEqual(surface["status"], "TESTED")
        # Existing target updates intentionally aggregate linkage references;
        # status derivation must not add any further parent claims.
        self.assertEqual(surface["hypothesis_ids"], ["HYP-parent", "HYP-001"])
        self.assertEqual(surface["experiment_ids"], ["EXP-parent", "EXP-001"])
        self.assertEqual(surface["evidence_references"], ["REQ-parent", "evidence/fixture.raw"])
        self.assertEqual(surface["tested_paths"], ["parent claim"])

    def test_recalculation_does_not_widen_parent_dimensions_evidence_or_paths(self):
        surface = {"id": "fixture", "status": "PARTIAL", "targets": [{"status": "TESTED"}],
                   "dimensions": {"operations": ["read"]}, "evidence_references": ["REQ-parent"],
                   "tested_paths": ["parent path"], "hypothesis_ids": ["HYP-parent"], "experiment_ids": ["EXP-parent"]}
        before = json.loads(json.dumps(surface))
        document = {"surfaces": [surface], "gaps": []}
        self.assertTrue(coverage.recalculate_surface_statuses(document))
        self.assertEqual(surface["status"], "TESTED")
        for field in ("dimensions", "evidence_references", "tested_paths", "hypothesis_ids", "experiment_ids"):
            self.assertEqual(surface[field], before[field])

    def test_final_open_gap_close_recalculates_tested_account_session_shape(self):
        self.init()
        common = {"surface": "account_sessions", "status": "TESTED", "hypothesis": ["HYP-001"], "experiment": ["EXP-001"], "evidence": ["evidence/fixture.raw"], "operations": [], "principals": [], "mechanisms": [], "relationships": [], "tested_path": [], "untested_path": [], "deferred_path": []}
        for target_id in ("account_session_audience_binding", "account_session_component_permission", "account_session_component_lifecycle"):
            coverage.update_coverage(self.root, type("Args", (), dict(common, target=target_id))())
        gap_args = type("Args", (), {"surface": "account_sessions", "target": "account_session_component_lifecycle", "title": "Lifecycle", "description": "Fixture gap", "priority": "medium", "reason": "Fixture", "dimensions": None, "prerequisite": [], "discovered_by": "manual", "hypothesis": [], "experiment": [], "evidence": []})()
        gap = coverage.create_gap(self.root, gap_args)
        state = json.loads((self.root / "state/coverage.json").read_text())
        self.assertEqual(next(item for item in state["surfaces"] if item["id"] == "account_sessions")["status"], "PARTIAL")
        close_args = type("Args", (), {"gap": gap["id"], "reason": "Fixture completed", "hypothesis": ["HYP-001"], "experiment": ["EXP-001"], "evidence": ["evidence/fixture.raw"]})()
        coverage.close_gap(self.root, close_args, "CLOSED")
        state = json.loads((self.root / "state/coverage.json").read_text())
        self.assertEqual(next(item for item in state["surfaces"] if item["id"] == "account_sessions")["status"], "TESTED")

    def test_tested_target_requires_and_keeps_evidence_links(self):
        self.init()
        update = type("Args", (), {
            "surface": "account_sessions", "target": "account_session_audience_binding", "status": "TESTED",
            "hypothesis": ["HYP-001"], "experiment": ["EXP-001"], "evidence": ["evidence/fixture.raw"],
            "operations": ["token issuance", "token consumption"], "principals": ["D", "C_TO_D"], "mechanisms": ["AccountSession"], "relationships": ["owner"],
            "tested_path": ["audience binding"], "untested_path": [], "deferred_path": [],
        })()
        target = coverage.update_coverage(self.root, update)
        self.assertEqual(target["status"], "TESTED")
        self.assertEqual(target["evidence_references"], ["evidence/fixture.raw"])

    def test_account_session_multi_target_and_account_link_partial_examples(self):
        self.init()
        common = {"surface": "account_sessions", "status": "PARTIAL", "hypothesis": ["HYP-001"], "experiment": ["EXP-001"], "evidence": ["evidence/fixture.raw"], "operations": [], "principals": [], "mechanisms": ["AccountSession"], "relationships": [], "tested_path": [], "untested_path": [], "deferred_path": []}
        for target_id in ("account_session_audience_binding", "account_session_component_permission"):
            args = type("Args", (), dict(common, target=target_id))()
            coverage.update_coverage(self.root, args)
        state = json.loads((self.root / "state" / "coverage.json").read_text())
        session = next(item for item in state["surfaces"] if item["id"] == "account_sessions")
        self.assertEqual([item["status"] for item in session["targets"] if item["status"] == "PARTIAL"], ["PARTIAL", "PARTIAL"])

    def test_summary_is_deterministic_and_has_no_percentage(self):
        self.init()
        first = self.run_cli("summary")
        second = self.run_cli("summary")
        self.assertEqual(first, second)
        self.assertIn("status counts:", first)
        self.assertNotIn("%", first)
        self.assertIn("untested surfaces:", first)

    def test_taxonomy_gap_requires_target_and_custom_surface_may_omit_it(self):
        self.init()
        args = type("Args", (), {"surface": "accounts", "target": None, "title": "Gap", "description": "Gap", "priority": "low", "reason": "Review", "dimensions": None, "prerequisite": [], "discovered_by": "manual", "hypothesis": [], "experiment": [], "evidence": []})()
        with self.assertRaisesRegex(ValueError, "require --target"):
            coverage.create_gap(self.root, args)
        custom = type("Args", (), {"surface": "custom_surface", "title": "Custom", "description": "Custom surface"})()
        coverage.add_surface(self.root, custom)
        args.surface = "custom_surface"
        gap = coverage.create_gap(self.root, args)
        self.assertIsNone(gap["target_id"])

    def test_unknown_and_cross_surface_targets_rejected(self):
        self.init()
        args = type("Args", (), {"surface": "accounts", "target": "does_not_exist", "title": "Gap", "description": "Gap", "priority": "low", "reason": "Review", "dimensions": None, "prerequisite": [], "discovered_by": "manual", "hypothesis": [], "experiment": [], "evidence": []})()
        with self.assertRaisesRegex(ValueError, "unknown target"):
            coverage.create_gap(self.root, args)
        args.target = "account_link_browser_binding"
        with self.assertRaisesRegex(ValueError, "unknown target"):
            coverage.create_gap(self.root, args)

    def test_gap_target_linkage_and_show_output(self):
        self.init()
        args = type("Args", (), {"surface": "account_sessions", "target": "account_session_component_lifecycle", "title": "Lifecycle", "description": "Gap", "priority": "high", "reason": "Not tested", "dimensions": '{"operations":["lifecycle/action"]}', "prerequisite": [], "discovered_by": "manual", "hypothesis": [], "experiment": [], "evidence": []})()
        gap = coverage.create_gap(self.root, args)
        state = json.loads((self.root / "state" / "coverage.json").read_text())
        surface = next(item for item in state["surfaces"] if item["id"] == "account_sessions")
        target = next(item for item in surface["targets"] if item["id"] == args.target)
        self.assertEqual(gap["target_id"], args.target)
        self.assertIn(gap["id"], surface["gap_ids"])
        self.assertIn(gap["id"], target["gap_ids"])
        shown = io.StringIO()
        with contextlib.redirect_stdout(shown):
            coverage.show_surface(self.root, "account_sessions")
        rendered = json.loads(shown.getvalue())
        shown_target = next(item for item in rendered["targets"] if item["id"] == args.target)
        self.assertEqual(shown_target["coverage_gaps"][0]["target_id"], args.target)

    def test_close_and_defer_preserve_target_linkage(self):
        self.init()
        base = {"surface": "accounts", "target": "account_root_retrieval", "title": "Gap", "description": "Gap", "priority": "low", "reason": "Review", "dimensions": None, "prerequisite": [], "discovered_by": "manual", "hypothesis": [], "experiment": [], "evidence": []}
        first = coverage.create_gap(self.root, type("Args", (), base)())
        second = coverage.create_gap(self.root, type("Args", (), base)())
        close_args = type("Args", (), {"gap": first["id"], "reason": "Covered", "hypothesis": ["HYP-001"], "experiment": ["EXP-001"], "evidence": ["evidence/fixture.raw"]})()
        defer_args = type("Args", (), {"gap": second["id"], "reason": "Setup required", "hypothesis": [], "experiment": [], "evidence": []})()
        coverage.close_gap(self.root, close_args, "CLOSED")
        coverage.close_gap(self.root, defer_args, "DEFERRED")
        state = json.loads((self.root / "state" / "coverage.json").read_text())
        self.assertEqual({item["id"]: item["target_id"] for item in state["gaps"]}, {first["id"]: "account_root_retrieval", second["id"]: "account_root_retrieval"})

    def test_dimensions_validation_errors_are_safe_and_specific(self):
        self.init()
        base = {"surface": "accounts", "target": "account_root_retrieval", "title": "Gap", "description": "Gap", "priority": "low", "reason": "Review", "prerequisite": [], "discovered_by": "manual", "hypothesis": [], "experiment": [], "evidence": []}
        for raw, message in (("not-json", "expected a JSON object"), ("[]", "expected a JSON object"), ('{"unknown":[]}', "unknown dimension"), ('{"operations":"read"}', "must be an array"), ('{"operations":["not-an-operation"]}', "invalid value")):
            args = type("Args", (), dict(base, dimensions=raw))()
            with self.assertRaisesRegex(ValueError, message):
                coverage.create_gap(self.root, args)

    def test_legacy_gap_target_migration_is_narrow_and_idempotent(self):
        self.init()
        path = self.root / "state" / "coverage.json"
        state = json.loads(path.read_text())
        surface = next(item for item in state["surfaces"] if item["id"] == "account_sessions")
        gap = {"id": "GAP-001", "surface": "account_sessions", "title": "AccountSession credential lifecycle", "status": "OPEN", "priority": "high", "dimensions": {}, "reason": "Legacy", "created_at": "created", "updated_at": "updated", "related_hypotheses": ["HYP-001"], "related_experiments": ["EXP-001"]}
        state["gaps"] = [gap]
        surface["gap_ids"] = ["GAP-001"]
        path.write_text(json.dumps(state, indent=2) + "\n")
        first = coverage.migrate_legacy_gap_target(self.root)
        migrated = json.loads(path.read_text())
        migrated_gap = migrated["gaps"][0]
        self.assertEqual(first, "migrated")
        self.assertEqual(migrated_gap["target_id"], "account_session_component_lifecycle")
        self.assertEqual((migrated_gap["created_at"], migrated_gap["updated_at"]), ("created", "updated"))
        target = next(item for item in next(item for item in migrated["surfaces"] if item["id"] == "account_sessions")["targets"] if item["id"] == "account_session_component_lifecycle")
        self.assertIn("GAP-001", target["gap_ids"])
        after_first = path.read_bytes()
        self.assertEqual(coverage.migrate_legacy_gap_target(self.root), "already_migrated")
        self.assertEqual(path.read_bytes(), after_first)

    def write_experiment(self, experiment_id, evidence_records=None, external_records=None):
        directory = self.root / "experiments" / experiment_id
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "experiment.json").write_text(json.dumps({
            "id": experiment_id,
            "hypothesis_id": "HYP-001",
            "lifecycle": "completed",
            "evidence_records": evidence_records or [],
            "external_evidence_records": external_records or [],
        }))

    def test_native_req_evidence_resolves_to_logical_ids(self):
        self.write_experiment("EXP-035", [
            "experiments/EXP-035/responses/REQ-023.raw",
            "experiments/EXP-035/responses/REQ-024.raw",
            "experiments/EXP-035/responses/REQ-025.raw",
            "experiments/EXP-035/responses/REQ-026.raw",
        ])
        coverage.validate_references(self.root, [], ["EXP-035"], ["REQ-024", "REQ-025", "REQ-026"])

    def test_nonexistent_and_wrong_experiment_req_evidence_rejected(self):
        self.write_experiment("EXP-035", ["experiments/EXP-035/responses/REQ-024.raw"])
        self.write_experiment("EXP-034", ["experiments/EXP-034/responses/REQ-023.raw"])
        with self.assertRaisesRegex(ValueError, "REQ-025"):
            coverage.validate_references(self.root, [], ["EXP-035"], ["REQ-025"])
        with self.assertRaisesRegex(ValueError, "REQ-024"):
            coverage.validate_references(self.root, [], ["EXP-034"], ["REQ-024"])

    def test_req_matching_is_exact_not_prefix_based(self):
        self.write_experiment("EXP-035", ["experiments/EXP-035/responses/REQ-0240.raw"])
        with self.assertRaisesRegex(ValueError, "REQ-024"):
            coverage.validate_references(self.root, [], ["EXP-035"], ["REQ-024"])
        coverage.validate_references(self.root, [], ["EXP-035"], ["REQ-0240"])

    def test_external_and_mixed_evidence_references_still_validate(self):
        manifest = self.root / "experiments" / "EXP-034" / "external-evidence" / "EXT-001.json"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(json.dumps({"id": "EXT-001", "raw_artifact": "experiments/EXP-034/external-evidence/EXT-001.raw"}))
        self.write_experiment("EXP-034", ["experiments/EXP-034/responses/REQ-021.raw"], ["experiments/EXP-034/external-evidence/EXT-001.json"])
        coverage.validate_references(self.root, [], ["EXP-034"], ["REQ-021", "EXT-001"])

    def test_account_session_style_external_coverage_reference_remains_valid(self):
        records = []
        for number in range(1, 5):
            path = self.root / "experiments" / "EXP-034" / "external-evidence" / f"EXT-{number:03d}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"id": f"EXT-{number:03d}", "raw_artifact": f"experiments/EXP-034/external-evidence/EXT-{number:03d}.raw"}))
            records.append(f"experiments/EXP-034/external-evidence/EXT-{number:03d}.json")
        self.write_experiment("EXP-034", external_records=records)
        coverage.validate_references(self.root, [], ["EXP-034"], ["EXT-001", "EXT-002", "EXT-003", "EXT-004"])

    def test_evidence_validation_does_not_modify_artifacts(self):
        artifact = self.root / "experiments" / "EXP-035" / "responses" / "REQ-024.raw"
        artifact.parent.mkdir(parents=True, exist_ok=True)
        artifact.write_bytes(b"immutable offline response")
        before = artifact.read_bytes()
        self.write_experiment("EXP-035", ["experiments/EXP-035/responses/REQ-024.raw"])
        coverage.validate_references(self.root, [], ["EXP-035"], ["REQ-024"])
        self.assertEqual(artifact.read_bytes(), before)

    def test_reconciliation_representation_dedup_and_no_inference(self):
        self.init()
        self.write_experiment("EXP-035", ["experiments/EXP-035/responses/REQ-024.raw"])
        (self.root / "state" / "experiments.json").write_text(json.dumps({"experiments": [
            {"id": "EXP-035", "title": "Reconstructed duplicate", "lifecycle": "completed", "classification": "observation"},
            {"id": "LOG-001", "title": "Historical unlinked", "lifecycle": "completed", "classification": "historical_contaminated", "contamination_status": "historical_contaminated"},
        ]}))
        state_path = self.root / "state" / "coverage.json"
        state = json.loads(state_path.read_text())
        sessions = next(item for item in state["surfaces"] if item["id"] == "account_sessions")
        sessions["targets"][0]["experiment_ids"] = ["EXP-035"]
        sessions["targets"][1]["experiment_ids"] = ["EXP-035"]
        state_path.write_text(json.dumps(state, indent=2) + "\n")
        output = self.run_cli("reconcile")
        self.assertEqual(output, self.run_cli("reconcile"))
        self.assertEqual(output.count("EXP-035"), 1)
        self.assertIn("account_sessions/", output)
        self.assertIn("REQ-024", output)
        self.assertIn("LOG-001 Historical unlinked", output)
        self.assertIn("EXP-001 -", output)
        self.assertIn("coverage: none", output)
        self.assertNotIn("Reconstructed duplicate", output)
        self.assertIn("historical_contaminated", output)

    def test_reconciliation_multiple_targets_and_filters(self):
        self.init()
        self.write_experiment("EXP-034", ["experiments/EXP-034/responses/REQ-020.raw"])
        state_path = self.root / "state" / "coverage.json"
        state = json.loads(state_path.read_text())
        sessions = next(item for item in state["surfaces"] if item["id"] == "account_sessions")
        sessions["experiment_ids"] = ["EXP-034"]
        sessions["targets"][0]["experiment_ids"] = ["EXP-034"]
        sessions["targets"][1]["experiment_ids"] = ["EXP-034"]
        state_path.write_text(json.dumps(state, indent=2) + "\n")
        represented = self.run_cli("reconcile", "--represented")
        self.assertIn("EXP-034", represented)
        self.assertIn("account_sessions", represented)
        self.assertNotIn("UNRECONCILED COMPLETED EXPERIMENTS", represented)
        selected = self.run_cli("reconcile", "--experiment", "EXP-034")
        self.assertIn("REQ-020", selected)
        with self.assertRaisesRegex(SystemExit, "unknown experiment"):
            self.run_cli("reconcile", "--experiment", "EXP-999")

    def test_reconciliation_incomplete_missing_conclusion_and_unreconciled_filter(self):
        self.init()
        self.write_experiment("EXP-033", [])
        interrupted = self.root / "experiments" / "EXP-033" / "experiment.json"
        interrupted.write_text(json.dumps({"id": "EXP-033", "title": "Interrupted fixture", "lifecycle": "interrupted", "classification": "inconclusive"}))
        self.write_experiment("EXP-036", [])
        completed = self.root / "experiments" / "EXP-036" / "experiment.json"
        completed.write_text(json.dumps({"id": "EXP-036", "title": "Completed without conclusion", "lifecycle": "completed", "classification": "observation"}))
        output = self.run_cli("reconcile", "--unreconciled")
        self.assertIn("UNRECONCILED COMPLETED EXPERIMENTS", output)
        self.assertIn("EXP-036", output)
        self.assertIn("conclusion: no", output)
        self.assertIn("INCOMPLETE / INTERRUPTED / OTHER", output)
        self.assertIn("EXP-033", output)

    def test_reconciliation_external_evidence_and_read_only_state(self):
        self.init()
        manifest = self.root / "experiments" / "EXP-034" / "external-evidence" / "EXT-001.json"
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(json.dumps({"id": "EXT-001", "raw_artifact": "experiments/EXP-034/external-evidence/EXT-001.raw"}))
        self.write_experiment("EXP-034", ["experiments/EXP-034/responses/REQ-021.raw"], ["experiments/EXP-034/external-evidence/EXT-001.json"])
        import hashlib
        state_path = self.root / "state" / "coverage.json"
        before = hashlib.sha256(state_path.read_bytes()).digest()
        output = self.run_cli("reconcile", "--experiment", "EXP-034")
        after = hashlib.sha256(state_path.read_bytes()).digest()
        self.assertEqual(before, after)
        self.assertIn("REQ-021", output)
        self.assertIn("EXT-001", output)

    def test_public_ignore_rule_and_fixture_scan(self):
        ignore = (ROOT / ".gitignore").read_text()
        for name in ("state/", "experiments/", "evidence/", "backups/", "candidate-state/"):
            self.assertIn(name, ignore)
        config = json.loads((ROOT / "config" / "principals.json").read_text())
        for name in ("P", "C", "D", "U"):
            self.assertTrue(config["principals"][name]["account"].startswith("acct_"))


if __name__ == "__main__":
    unittest.main()
