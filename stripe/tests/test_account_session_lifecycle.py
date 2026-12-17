import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).parents[1]
HARNESS = ROOT / "harness" / "account-session"
spec = importlib.util.spec_from_file_location("account_session_lifecycle_server", HARNESS / "server.py")
server = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = server
spec.loader.exec_module(server)


class FakeResponse:
    status = 200
    headers = {"Content-Type": "application/json", "Request-Id": "req_mock"}

    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.body


class AccountSessionLifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=HARNESS)
        self.evidence = Path(self.temp.name)
        server.reset_run_state()

    def tearDown(self):
        server.reset_run_state()
        self.temp.cleanup()

    def test_default_mode_creates_fresh_sessions(self):
        calls = []
        bodies = [b'{"id":"as_one","client_secret":"acs_test_one"}', b'{"id":"as_two","client_secret":"acs_test_two"}']

        def opener(request):
            calls.append(request)
            return FakeResponse(bodies[len(calls) - 1])

        with patch.object(server, "LIFECYCLE_MODE", False), patch.object(server, "EVIDENCE_DIR", self.evidence), patch.object(server.credentials, "require", return_value="sk_test_server_only"):
            first = server.handle_account_session_request(opener)
            second = server.handle_account_session_request(opener)

        self.assertNotEqual(first, second)
        self.assertEqual(len(calls), 2)
        self.assertEqual(server.run_diagnostics()["stripe_account_session_creations"], 2)

    def test_lifecycle_mode_reuses_one_secret_and_creates_once(self):
        calls = []
        body = b'{"id":"as_lifecycle","client_secret":"acs_test_frozen"}'

        def opener(request):
            calls.append(request)
            return FakeResponse(body)

        with patch.object(server, "LIFECYCLE_MODE", True), patch.object(server, "EVIDENCE_DIR", self.evidence), patch.object(server.credentials, "require", return_value="sk_test_server_only"):
            first = server.handle_account_session_request(opener)
            second = server.handle_account_session_request(opener)
            diagnostics = server.run_diagnostics()

        self.assertEqual(first, {"client_secret": "acs_test_frozen"})
        self.assertEqual(second, first)
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(list(self.evidence.glob("*.raw"))), 1)
        self.assertEqual(diagnostics, {
            "lifecycle_mode": True,
            "browser_account_session_requests": 2,
            "stripe_account_session_creations": 1,
            "cache_returns": 1,
        })
        events = (self.evidence / "lifecycle-events.jsonl").read_text()
        self.assertIn("account_session_created", events)
        self.assertIn("account_session_returned_from_memory_cache", events)
        self.assertNotIn("acs_test_frozen", events)
        self.assertNotIn("sk_test_server_only", events)

    def test_diagnostics_has_no_secret_values(self):
        with patch.object(server, "LIFECYCLE_MODE", True), patch.object(server, "EVIDENCE_DIR", self.evidence):
            diagnostics = server.run_diagnostics()
        rendered = json.dumps(diagnostics).lower()
        self.assertNotIn("client_secret", rendered)
        self.assertNotIn("secret", rendered)


if __name__ == "__main__":
    unittest.main()
