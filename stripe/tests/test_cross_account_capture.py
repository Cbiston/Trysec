import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
import recorder
import cross_account_capture as workflow


class Response:
    def __init__(self, status, body, request_id):
        self.status = status
        self.headers = {"Content-Type": "application/json", "Request-Id": request_id}
        self.body = json.dumps(body).encode()
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def read(self): return self.body


class CaptureMock:
    def __init__(self, mode="denied"):
        self.mode = mode
        self.calls = []
        self.mutations = []
        self.captured = False

    def __call__(self, request, timeout=30):
        path = "/" + request.full_url.split("/", 3)[-1].split("?", 1)[0]
        method = request.get_method()
        auth = request.headers.get("Authorization", "")
        principal = "D" if auth.endswith("_d") else "P"
        self.calls.append((method, path, principal, dict(request.headers)))
        if method == "GET" and path == "/v1/account":
            account = "acct_1UKhgZHtfw3izPe4" if principal == "D" else "acct_1UImLoHtfwLSNjPz"
            return Response(200, {"id": account, "object": "account", "livemode": False}, "req_account_" + principal)
        if method == "POST" and path == "/v1/payment_intents":
            self.mutations.append((principal, path))
            return Response(200, {"id": "pi_cap_mock", "object": "payment_intent", "client_secret": "pi_secret_mock",
                                  "amount": 100, "amount_received": 0, "amount_capturable": 100,
                                  "status": "requires_capture", "livemode": False, "latest_charge": "ch_cap_mock"}, "req_create")
        if method == "POST" and path == "/v1/payment_intents/pi_cap_mock/capture":
            self.mutations.append((principal, path))
            if principal == "D":
                if self.mode == "d_success":
                    self.captured = True
                    return Response(200, {"id": "pi_cap_mock", "object": "payment_intent", "amount": 100,
                                          "amount_received": 60, "amount_capturable": 0, "status": "succeeded",
                                          "livemode": False, "latest_charge": "ch_cap_mock"}, "req_d_success")
                if self.mode == "timeout":
                    raise TimeoutError("mock timeout")
                return Response(404, {"error": {"type": "invalid_request_error", "code": "resource_missing",
                                                  "message": "No such PaymentIntent"}}, "req_d_denied")
            if self.mode == "control_rejected":
                return Response(400, {"error": {"code": "amount_too_small", "message": "Amount must be at least $0.50 USD"}}, "req_p_rejected")
            self.captured = True
            return Response(200, {"id": "pi_cap_mock", "object": "payment_intent", "amount": 100,
                                  "amount_received": 60, "amount_capturable": 0, "status": "succeeded",
                                  "livemode": False, "latest_charge": "ch_cap_mock"}, "req_p_control")
        if method == "GET" and path == "/v1/payment_intents/pi_cap_mock":
            if self.captured:
                body = {"id": "pi_cap_mock", "object": "payment_intent", "amount": 100,
                        "amount_received": 60, "amount_capturable": 0, "status": "succeeded",
                        "livemode": False, "latest_charge": "ch_cap_mock"}
            else:
                body = {"id": "pi_cap_mock", "object": "payment_intent", "amount": 100,
                        "amount_received": 0, "amount_capturable": 100, "status": "requires_capture",
                        "livemode": False, "latest_charge": "ch_cap_mock"}
            if self.mode == "inconsistent":
                body["amount_capturable"] = 40
            return Response(200, body, "req_pi")
        if method == "GET" and path == "/v1/charges/ch_cap_mock":
            return Response(200, {"id": "ch_cap_mock", "object": "charge", "amount": 100,
                                  "amount_captured": 60 if self.captured else 0,
                                  "captured": self.captured, "payment_intent": "pi_cap_mock"}, "req_charge")
        raise AssertionError((method, path, principal))


class CrossAccountCaptureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.exp = self.root / "experiments" / "EXP-962"
        for name in ("requests", "responses", "post-state", "derived"):
            (self.exp / name).mkdir(parents=True)
        (self.exp / "experiment.json").write_text(json.dumps({"id": "EXP-962", "lifecycle": "active",
            "hypothesis_id": "HYP-043", "request_records": [], "evidence_records": []}))
        (self.exp / "journal.jsonl").write_text("")
        self.old_root, self.old_exps = recorder.ROOT, recorder.EXPERIMENTS
        recorder.ROOT, recorder.EXPERIMENTS = self.root, self.root / "experiments"
        self.current = patch.object(recorder, "current", return_value={"active_experiment": "EXP-962", "active_hypothesis": "HYP-043"})
        self.accounts = patch.object(recorder, "configured_account", side_effect=lambda p: "acct_1UImLoHtfwLSNjPz" if p == "P" else "acct_1UKhgZHtfw3izPe4")
        self.creds = patch.object(workflow.credentials, "require", side_effect=lambda _root, var: "sk_test_p" if var == "STRIPE_SECRET_KEY" else "sk_test_d")
        self.current.start(); self.accounts.start(); self.creds.start()

    def tearDown(self):
        self.creds.stop(); self.accounts.stop(); self.current.stop()
        recorder.ROOT, recorder.EXPERIMENTS = self.old_root, self.old_exps
        self.temp.cleanup()

    def run_workflow(self, mode="denied", **kwargs):
        mock = CaptureMock(mode)
        result = workflow.run("EXP-962", "k-fixture", "k-d-capture", "k-p-control",
                              "http://127.0.0.1:9999", opener=mock,
                              allow_test_mode_mutation=True, approval_token="I_UNDERSTAND", **kwargs)
        return result, mock

    def test_denied_then_p_control_and_final_state(self):
        result, mock = self.run_workflow()
        self.assertEqual(result["d_status"], 404)
        self.assertEqual(result["p_control_status"], 200)
        self.assertEqual(result["final"]["amount_received"], 60)
        self.assertTrue(mock.captured)
        self.assertEqual(len([x for x in mock.mutations if x[0] == "D"]), 1)

    def test_d_success_stops_before_control(self):
        mock = CaptureMock("d_success")
        with self.assertRaises(workflow.AuthorizationInvariantError):
            workflow.run("EXP-962", "a", "b", "c", "http://127.0.0.1:9999", opener=mock,
                         allow_test_mode_mutation=True, approval_token="I_UNDERSTAND")
        self.assertNotIn(("P", "/v1/payment_intents/pi_cap_mock/capture"), mock.mutations)

    def test_timeout_reconciles_without_retry(self):
        mock = CaptureMock("timeout")
        with self.assertRaises(recorder.AmbiguousOutcome):
            workflow.run("EXP-962", "a", "b", "c", "http://127.0.0.1:9999", opener=mock,
                         allow_test_mode_mutation=True, approval_token="I_UNDERSTAND")
        self.assertEqual(len([x for x in mock.calls if x[0] == "POST" and x[2] == "D"]), 1)
        self.assertGreaterEqual(len([x for x in mock.calls if x[0] == "GET"]), 4)

    def test_inconsistent_state_fails_closed(self):
        with self.assertRaises(recorder.AccountingInvariantError): self.run_workflow("inconsistent")

    def test_redaction_and_headers(self):
        result, mock = self.run_workflow()
        serialized = json.dumps(result)
        self.assertNotIn("client_secret", serialized)
        self.assertNotIn("sk_test_", serialized)
        d_capture = [x for x in mock.calls if x[0] == "POST" and x[2] == "D"][0]
        self.assertNotIn("Stripe-account", {k.title() for k in d_capture[3]})
        self.assertIn("X-Bug-Bounty", {k.title() for k in d_capture[3]})

    def test_missing_gate_duplicate_keys_and_unsafe_host_fail(self):
        with self.assertRaises(ValueError):
            workflow.run("EXP-962", "same", "same", "third", "http://127.0.0.1:9", opener=CaptureMock(),
                         allow_test_mode_mutation=True, approval_token="I_UNDERSTAND")
        with self.assertRaises(PermissionError):
            workflow.run("EXP-962", "a", "b", "c", "http://127.0.0.1:9", opener=CaptureMock(),
                         allow_test_mode_mutation=False, approval_token="I_UNDERSTAND")
        with self.assertRaises(ValueError):
            workflow.run("EXP-962", "a", "b", "c", "https://evil.example", opener=CaptureMock(),
                         allow_test_mode_mutation=True, approval_token="I_UNDERSTAND")

    def test_minimum_capture_validation_prevents_mutation(self):
        mock = CaptureMock()
        with self.assertRaises(ValueError):
            workflow.run("EXP-962", "a", "b", "c", "http://127.0.0.1:9999", opener=mock,
                         allow_test_mode_mutation=True, approval_token="I_UNDERSTAND", capture_amount=40)
        self.assertEqual(mock.calls, [])

    def test_rejected_control_reconciles_before_failure(self):
        mock = CaptureMock("control_rejected")
        with self.assertRaises(recorder.AccountingInvariantError):
            workflow.run("EXP-962", "a", "b", "c", "http://127.0.0.1:9999", opener=mock,
                         allow_test_mode_mutation=True, approval_token="I_UNDERSTAND")
        self.assertEqual(len([x for x in mock.calls if x[0] == "POST" and x[2] == "P"]), 2)
        self.assertGreaterEqual(len([x for x in mock.calls if x[0] == "GET"]), 6)

    def test_live_key_rejected(self):
        with patch.object(workflow.credentials, "require", return_value="sk_live_bad"):
            with self.assertRaises(PermissionError):
                workflow.run("EXP-962", "a", "b", "c", "http://127.0.0.1:9", opener=CaptureMock(),
                             allow_test_mode_mutation=True, approval_token="I_UNDERSTAND")

    def test_capture_endpoint_is_exact(self):
        with self.assertRaises(ValueError):
            workflow._record(self.exp, {"request_records": [], "evidence_records": []}, "REQ-X", "D", "POST",
                             "/v1/not-payment-intents/pi_cap_mock/capture", ["amount_to_capture=40"], "k",
                             "http://127.0.0.1:9", "sk_test_d", 1, CaptureMock(), mutation=True)

    def test_evidence_collision_fails_closed(self):
        (self.exp / "responses" / "REQ-CA-CAPTURE-D.raw").write_bytes(b"immutable")
        with self.assertRaises(recorder.EvidenceCaptureError): self.run_workflow()

    def test_fixture_reuse_is_rejected(self):
        prior = self.root / "experiments" / "EXP-961"
        prior.mkdir()
        (prior / "experiment.json").write_text(json.dumps({"id": "EXP-961", "payment_intent_id": "pi_cap_mock", "charge_id": "ch_cap_mock"}))
        with self.assertRaises(PermissionError): self.run_workflow()


if __name__ == "__main__": unittest.main()
