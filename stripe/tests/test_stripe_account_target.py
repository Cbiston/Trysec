import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
import recorder


class StripeAccountTargetTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.experiment = self.root / "experiments" / "EXP-FIXTURE"
        (self.experiment / "requests").mkdir(parents=True)
        (self.experiment / "responses").mkdir()
        (self.experiment / "experiment.json").write_text(json.dumps({"id": "EXP-FIXTURE", "lifecycle": "active"}))
        (self.experiment / "journal.jsonl").write_text("")
        (self.root / "fixture.json").write_text('{"fixture":true}\n')
        self.original_root = recorder.ROOT
        self.original_experiments = recorder.EXPERIMENTS
        recorder.ROOT = self.root
        recorder.EXPERIMENTS = self.root / "experiments"

    def tearDown(self):
        recorder.ROOT = self.original_root
        recorder.EXPERIMENTS = self.original_experiments
        self.temp.cleanup()

    def args(self, principal="P", target="U"):
        return SimpleNamespace(
            experiment="EXP-FIXTURE", principal=principal, stripe_account_target=target,
            name="target-control", method="GET", path="/v1/account", data=[],
            dry_run=True, fixture="fixture.json", fixture_status=200,
            simulate_interruption=False,
        )

    def test_p_with_u_target_records_separate_authentication_and_target(self):
        with patch.dict(os.environ, {"STRIPE_U_ACCOUNT_ID": "acct_test_unrelated_u"}, clear=False), \
             patch.object(recorder.urllib.request, "urlopen") as urlopen:
            recorder.request_cmd(self.args())
        record = json.loads((self.experiment / "requests/REQ-001.json").read_text())
        self.assertEqual(record["principal"], "P")
        self.assertEqual(record["stripe_account_target"], "U")
        self.assertEqual(record["resolved_stripe_account_header"], "acct_test_unrelated_u")
        self.assertEqual(record["request_headers"]["Stripe-Account"], "acct_test_unrelated_u")
        self.assertNotIn("P_AS_U", record["authentication_context"])
        urlopen.assert_not_called()

    def test_missing_u_account_id_fails_before_request_record(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("STRIPE_U_ACCOUNT_ID", None)
            with self.assertRaisesRegex(SystemExit, "STRIPE_U_ACCOUNT_ID"):
                recorder.request_cmd(self.args())
        self.assertEqual(list((self.experiment / "requests").glob("*.json")), [])

    def test_p_as_d_context_remains_delegated_and_is_not_p_as_u(self):
        target, account = recorder.stripe_account_context("P_AS_D")
        self.assertIsNone(target)
        self.assertEqual(account, recorder.configured_account("D"))
        self.assertIn("P_AS_D", recorder.PRINCIPALS)
        self.assertNotIn("P_AS_U", recorder.PRINCIPALS)

    def test_r_is_a_supported_principal_and_explicit_target(self):
        with patch.dict(os.environ, {"CONNECTED_R_SECRET": "sk_test_r", "STRIPE_R_ACCOUNT_ID": "acct_test_r"}, clear=False), \
             patch.object(recorder.urllib.request, "urlopen") as urlopen:
            recorder.request_cmd(self.args(principal="R", target=None))
        record = json.loads((self.experiment / "requests/REQ-001.json").read_text())
        self.assertEqual(record["principal"], "R")
        self.assertEqual(recorder.credential_variable("R"), "CONNECTED_R_SECRET")
        with patch.dict(os.environ, {"STRIPE_R_ACCOUNT_ID": "acct_test_r"}, clear=False):
            self.assertEqual(recorder.resolve_stripe_account_target("R"), "acct_test_r")
        urlopen.assert_not_called()

    def test_missing_r_credential_fails_closed(self):
        args = self.args(principal="R", target=None)
        args.fixture = None
        args.dry_run = False
        with patch.dict(os.environ, {"CONNECTED_R_SECRET": ""}, clear=False), \
             patch.object(recorder.urllib.request, "urlopen") as urlopen:
            with self.assertRaisesRegex(SystemExit, "CONNECTED_R_SECRET"):
                recorder.request_cmd(args)
        urlopen.assert_not_called()

    def test_target_resolution_supports_existing_account_targets_without_authorization_claim(self):
        with patch.dict(os.environ, {"STRIPE_D_ACCOUNT_ID": "acct_test_connected_d"}, clear=False):
            target, account = recorder.stripe_account_context("P", "D")
        self.assertEqual((target, account), ("D", "acct_test_connected_d"))
        self.assertEqual(recorder.PRINCIPALS["P"], "Platform P authenticated as itself.")


if __name__ == "__main__":
    unittest.main()
