import json
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
import recorder


class MockHandler(BaseHTTPRequestHandler):
    seen_headers = []
    def do_POST(self):
        type(self).seen_headers.append(dict(self.headers))
        if self.path.endswith("timeout"):
            time.sleep(0.15)
        if self.path.endswith("reject"):
            status, body = 400, {"error": {"type": "invalid_request_error"}}
        else:
            status, body = 200, {"id": "trr_mock", "amount": 60}
        payload = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Request-Id", "req_mock_" + self.path.rsplit("/", 1)[-1])
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        try:
            self.wfile.write(payload)
        except BrokenPipeError:
            pass

    def do_GET(self):
        if self.path.endswith("/v1/transfers/redirect"):
            self.send_response(302)
            self.send_header("Location", "https://example.invalid/redirected")
            self.end_headers()
            return
        if self.path.endswith("/reversals/trr_mock"):
            body = {"id": "trr_mock", "amount": 60, "transfer": "tr_test", "object": "transfer_reversal"}
        elif self.path.endswith("/reversals"):
            body = {"data": [{"id": "trr_mock", "amount": 60, "transfer": "tr_test", "object": "transfer_reversal"}]}
        else:
            body = {"id": "tr_test", "object": "transfer", "amount": 100, "amount_reversed": 60, "reversed": False}
        payload = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Request-Id", "req_mock_post_state")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_args):
        pass


class RecorderConcurrencyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "experiments/EXP-900/requests").mkdir(parents=True)
        (self.root / "experiments/EXP-900/responses").mkdir()
        (self.root / "experiments/EXP-900/post-state").mkdir()
        (self.root / "experiments/EXP-900/derived").mkdir()
        (self.root / "experiments/EXP-900/experiment.json").write_text(json.dumps({
            "id": "EXP-900", "request_records": [], "evidence_records": []
        }))
        (self.root / "experiments/EXP-900/journal.jsonl").write_text("")
        self.original = (recorder.ROOT, recorder.EXPERIMENTS)
        recorder.ROOT = self.root
        recorder.EXPERIMENTS = self.root / "experiments"
        MockHandler.seen_headers = []
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), MockHandler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        recorder.ROOT, recorder.EXPERIMENTS = self.original
        self.temp.cleanup()

    def specs(self, suffix_a="success", suffix_b="success"):
        return [
            {"request_id": "REQ-901", "path": "/" + suffix_a, "data": ["amount=60"], "idempotency_key": "key-a"},
            {"request_id": "REQ-902", "path": "/" + suffix_b, "data": ["amount=60"], "idempotency_key": "key-b"},
        ]

    def execute(self, specs, timeout=1):
        exp = self.root / "experiments/EXP-900"
        return recorder.run_concurrent_requests(exp, specs, base_url=self.base, timeout=timeout, secret="sk_test_local", allow_test_mode_mutation=True)

    def test_simultaneous_success_records_independent_timing_and_hashes(self):
        results = self.execute(self.specs())
        self.assertEqual([r["response"]["status"] for r in results], [200, 200])
        self.assertEqual([r["attempts"] for r in results], [1, 1])
        for r in results:
            self.assertTrue(r["idempotency_key_hash"])
            self.assertTrue(r["dispatch_monotonic_ns"])
            self.assertTrue(r["response_timing"]["response_monotonic_ns"])
            self.assertTrue(r["stripe_request_id"].startswith("req_mock_"))
            self.assertTrue((self.root / r["response"]["raw_artifact"]).is_file())

    def test_success_and_rejection_are_both_recorded(self):
        results = self.execute(self.specs("success", "reject"))
        self.assertEqual(results[0]["response"]["status"], 200)
        self.assertEqual(results[1]["response"]["status"], 400)
        self.assertEqual([r["attempts"] for r in results], [1, 1])

    def test_timeout_is_ambiguous_and_not_retried(self):
        results = self.execute(self.specs("success", "timeout"), timeout=0.05)
        self.assertEqual(results[0]["attempts"], 1)
        self.assertEqual(results[1]["outcome"], "ambiguous")
        self.assertTrue(results[1]["response_missing"])

    def test_missing_evidence_stops_run(self):
        (self.root / "experiments/EXP-900/responses/REQ-901.raw").write_bytes(b"existing")
        with self.assertRaises(recorder.EvidenceCaptureError):
            self.execute(self.specs())

    def test_authoritative_post_state_retrieval_records_and_verifies(self):
        verified = recorder.retrieve_transfer_post_state(self.root / "experiments/EXP-900", "tr_test", base_url=self.base, secret="sk_test_local", expected_amount=100)
        self.assertEqual(verified["amount_reversed"], 60)
        self.assertEqual(verified["reversal_ids"], ["trr_mock"])
        self.assertEqual(len(list((self.root / "experiments/EXP-900/post-state").glob("POST-*.json"))), 3)

    def test_inconsistent_accounting_is_rejected(self):
        transfer = {"amount": 100, "amount_reversed": 120, "reversed": True}
        reversals = {"data": [{"id": "trr_a", "amount": 60}, {"id": "trr_b", "amount": 60}]}
        with self.assertRaises(recorder.AccountingInvariantError):
            recorder.verify_transfer_post_state(transfer, reversals, expected_amount=100)

    def test_live_mode_requires_explicit_test_gate(self):
        with self.assertRaises(PermissionError):
            recorder.run_concurrent_requests(self.root / "experiments/EXP-900", self.specs(), secret="sk_live_local", allow_test_mode_mutation=True)
        with self.assertRaises(PermissionError):
            recorder.run_concurrent_requests(self.root / "experiments/EXP-900", self.specs(), base_url="https://api.stripe.com", secret="sk_test_local", allow_test_mode_mutation=False)

    def test_client_interval_overlap_is_recorded_without_server_claim(self):
        self.execute(self.specs())
        document=json.loads((self.root / "experiments/EXP-900/experiment.json").read_text())
        self.assertIn(document["client_timing_intervals"]["overlap"], (True, False))
        self.assertFalse(document["client_timing_intervals"]["server_simultaneity_established"])

    def test_non_platform_principal_is_rejected(self):
        bad=self.specs(); bad[0]["principal"]="C"
        with self.assertRaises(PermissionError): self.execute(bad)

    def test_non_approved_amount_is_rejected(self):
        bad=self.specs(); bad[0]["data"]=["amount=59"]
        with self.assertRaises(ValueError): self.execute(bad)

    def test_external_base_url_is_rejected(self):
        with self.assertRaises(ValueError):
            recorder.run_concurrent_requests(self.root / "experiments/EXP-900", self.specs(), base_url="https://example.invalid", secret="sk_test_local", allow_test_mode_mutation=True)

    def test_redirects_are_not_followed(self):
        with self.assertRaises(recorder.AmbiguousOutcome):
            recorder.retrieve_transfer_post_state(self.root / "experiments/EXP-900", "redirect", base_url=self.base, secret="sk_test_local", expected_amount=100)

    def test_reversal_object_amount_and_parent_are_verified(self):
        transfer={"id":"tr_test", "amount":100, "amount_reversed":60, "reversed":False}
        reversal_list={"data":[{"id":"rr_1", "amount":60}]}
        with self.assertRaises(recorder.AccountingInvariantError):
            recorder.verify_transfer_post_state(transfer, reversal_list, [{"id":"rr_1", "amount":59, "transfer":"tr_test"}], expected_amount=100, expected_transfer_id="tr_test")
        with self.assertRaises(recorder.AccountingInvariantError):
            recorder.verify_transfer_post_state(transfer, reversal_list, [{"id":"rr_1", "amount":60, "transfer":"tr_other"}], expected_amount=100, expected_transfer_id="tr_test")

    def test_bug_bounty_header_is_forced_and_secret_is_not_recorded(self):
        specs=self.specs()
        specs[0]["headers"]={"X-Bug-Bounty":"attacker-override"}
        self.execute(specs)
        self.assertEqual(len(MockHandler.seen_headers), 2)
        self.assertTrue(all(headers.get("X-Bug-Bounty") == "biston_c_k" for headers in MockHandler.seen_headers))
        records=[json.loads(path.read_text()) for path in (self.root / "experiments/EXP-900/requests").glob("REQ-*.json")]
        self.assertTrue(all(record.get("request_headers",{}).get("X-Bug-Bounty") == "biston_c_k" for record in records))
        self.assertTrue(all("sk_test_local" not in json.dumps(record) for record in records))

    def test_explicit_fixture_idempotency_hash_is_available(self):
        self.assertEqual(recorder.idempotency_key_hash("fixture-key"), recorder.idempotency_key_hash("fixture-key"))
        self.assertNotEqual(recorder.idempotency_key_hash("fixture-key"), recorder.idempotency_key_hash("other-key"))


if __name__ == "__main__":
    unittest.main()
