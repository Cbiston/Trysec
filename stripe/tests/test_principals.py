import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "bin"))
import credentials
import recorder


class PrincipalTests(unittest.TestCase):
    def test_public_config_records_verified_u_topology_without_secrets(self):
        config = json.loads((ROOT / "config/principals.json").read_text())
        self.assertIn("independent Connect platform/control", config["principals"]["U"]["role"])
        self.assertEqual(config["principals"]["U"]["verified_connected_accounts"], ["acct_1ULyt2PXScbJvT7o", "acct_1ULyt2PXScfme15k"])
        self.assertTrue(config["principals"]["U"]["account"].startswith("acct_"))
        self.assertNotIn("secret", json.dumps(config).lower())
        env_example = (ROOT / ".env.example").read_text()
        self.assertIn("STRIPE_U_ACCOUNT_ID=", env_example)
        self.assertIn("STRIPE_R_ACCOUNT_ID=", env_example)
        self.assertIn("CONNECTED_R_SECRET=", env_example)

    def test_u_account_id_comes_from_environment_when_present(self):
        with patch.dict(os.environ, {"STRIPE_U_ACCOUNT_ID": "acct_test_unrelated_u"}, clear=False):
            self.assertEqual(recorder.configured_account("U"), "acct_test_unrelated_u")
        self.assertEqual(recorder.configured_account("P_AS_D"), recorder.configured_account("D"))

    def test_u_secret_comes_from_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.dict(os.environ, {"CONNECTED_U_SECRET": "sk_test_fixture_u"}, clear=False):
                effective, _unknown, _warnings = credentials.load(root)
                self.assertEqual(effective["CONNECTED_U_SECRET"], "sk_test_fixture_u")
                self.assertEqual(credentials.require(root, "CONNECTED_U_SECRET"), "sk_test_fixture_u")

    def test_r_resolution_comes_from_config_and_conventional_secret(self):
        with patch.dict(os.environ, {"STRIPE_R_ACCOUNT_ID": "acct_test_r"}, clear=False):
            self.assertEqual(recorder.configured_account("R"), "acct_test_r")
        self.assertEqual(recorder.configured_account("R"), "acct_1UMQMNHtfwRVuouo")
        self.assertEqual(recorder.credential_variable("R"), "CONNECTED_R_SECRET")

    def test_principal_resolution_preserves_existing_contexts_and_rejects_p_as_u(self):
        self.assertEqual(set(("P", "C", "D", "P_AS_D", "U", "R")), set(recorder.PRINCIPALS))
        self.assertNotIn("P_AS_U", recorder.PRINCIPALS)
        self.assertEqual(recorder.credential_variable("P"), "STRIPE_SECRET_KEY")
        self.assertEqual(recorder.credential_variable("C"), "CONNECTED_C_SECRET")
        self.assertEqual(recorder.credential_variable("D"), "CONNECTED_D_SECRET")
        self.assertEqual(recorder.credential_variable("P_AS_D"), "STRIPE_SECRET_KEY")
        self.assertEqual(recorder.credential_variable("U"), "CONNECTED_U_SECRET")
        with self.assertRaises(ValueError):
            recorder.credential_variable("P_AS_U")

    def test_future_configured_principal_is_accepted_by_cli_without_recorder_change(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "principals.json"
            config.write_text(json.dumps({"principals": {
                "P": {"account": "acct_future_platform", "role": "Connect platform"},
                "F": {"account": "acct_future", "role": "future independent control"},
            }}))
            with patch.object(recorder, "CONFIG", Path(directory)), patch.object(recorder, "request_cmd") as request:
                recorder.main(["request", "EXP-001", "--principal", "F", "--name", "future", "--method", "GET", "--path", "/v1/account"])
            self.assertEqual(request.call_args.args[0].principal, "F")

    def test_unknown_principal_fails_closed(self):
        with self.assertRaises(ValueError):
            recorder.credential_variable("UNKNOWN")
        with self.assertRaises(ValueError):
            recorder.configured_account("UNKNOWN")

    def test_u_topology_remains_independent_from_core_principals(self):
        config = json.loads((ROOT / "config/coverage-schema.json").read_text())
        self.assertIn("U", config["dimensions"]["principals"])
        self.assertIn("unrelated account", config["dimensions"]["relationships"])
        topology = (ROOT / "notes/topology.md").read_text()
        self.assertIn("unrelated to P, C, and D", topology)
        self.assertIn("acct_1ULyt2PXScbJvT7o", topology)
        self.assertIn("acct_1ULyt2PXScfme15k", topology)
        self.assertIn("does not define `P_AS_U`", topology)


if __name__ == "__main__":
    unittest.main()
