import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
import recorder
import cross_account_refund as workflow


class Response:
    def __init__(self, status, body, request_id):
        self.status = status
        self.headers = {"Content-Type": "application/json", "Request-Id": request_id}
        self.body = json.dumps(body).encode()
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def read(self): return self.body


class RefundMock:
    def __init__(self, mode="denied"):
        self.mode = mode
        self.refunds = []
        self.calls = []
        self.mutations = []

    def __call__(self, request, timeout=30):
        url = request.full_url
        path = "/" + url.split("/", 3)[-1].split("?", 1)[0]
        method = request.get_method()
        auth = request.headers.get("Authorization", "")
        principal = "D" if auth.endswith("r") else "P"
        self.calls.append((method, path, principal, dict(request.headers)))
        if self.mode == "timeout" and method == "POST" and path == "/v1/refunds" and principal == "D":
            raise TimeoutError("mock timeout")
        if method == "GET" and path == "/v1/account":
            account = "acct_1UKhgZHtfw3izPe4" if principal == "D" else "acct_1UImLoHtfwLSNjPz"
            return Response(200, {"id": account, "object": "account", "livemode": False}, "req_account_" + principal)
        if method == "POST" and path == "/v1/payment_intents":
            self.mutations.append((principal, path))
            return Response(200, {"id":"pi_ca_mock", "object":"payment_intent", "client_secret":"pi_secret_mock",
                                  "amount":100, "amount_received":100, "status":"succeeded",
                                  "livemode":False, "latest_charge":"ch_ca_mock"}, "req_create")
        if method == "POST" and path == "/v1/refunds":
            self.mutations.append((principal, path))
            if principal == "D":
                if self.mode == "d_success":
                    body = {"id":"re_d_mock", "object":"refund", "amount":40, "status":"succeeded",
                            "charge":"ch_ca_mock", "payment_intent":"pi_ca_mock"}
                    self.refunds.append(body)
                    return Response(200, body, "req_d_success")
                return Response(404, {"error":{"type":"invalid_request_error", "code":"resource_missing",
                                               "message":"No such charge"}}, "req_d_denied")
            body = {"id":"re_p_mock", "object":"refund", "amount":40, "status":"succeeded",
                    "charge":"ch_ca_mock", "payment_intent":"pi_ca_mock"}
            self.refunds.append(body)
            return Response(200, body, "req_p_control")
        if method == "GET" and path == "/v1/payment_intents/pi_ca_mock":
            return Response(200, {"id":"pi_ca_mock", "object":"payment_intent", "amount":100,
                                  "amount_received":100, "status":"succeeded", "livemode":False,
                                  "latest_charge":"ch_ca_mock"}, "req_pi")
        if method == "GET" and path == "/v1/charges/ch_ca_mock":
            amount = sum(x["amount"] for x in self.refunds)
            if self.mode == "inconsistent": amount = 120
            return Response(200, {"id":"ch_ca_mock", "object":"charge", "amount":100,
                                  "amount_refunded":amount, "refunded":amount == 100,
                                  "payment_intent":"pi_ca_mock"}, "req_charge")
        if method == "GET" and path == "/v1/refunds":
            return Response(200, {"object":"list", "data":list(self.refunds)}, "req_list")
        if method == "GET" and path.startswith("/v1/refunds/"):
            rid = path.rsplit("/", 1)[1]
            return Response(200, next(x for x in self.refunds if x["id"] == rid), "req_refund")
        raise AssertionError((method, path, principal))


class CrossAccountRefundTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.exp = self.root / "experiments" / "EXP-942"
        for name in ("requests", "responses", "post-state", "derived"):
            (self.exp / name).mkdir(parents=True)
        (self.exp / "experiment.json").write_text(json.dumps({"id":"EXP-942", "lifecycle":"active",
            "request_records":[], "evidence_records":[]}))
        (self.exp / "journal.jsonl").write_text("")
        self.old_root, self.old_exps = recorder.ROOT, recorder.EXPERIMENTS
        recorder.ROOT, recorder.EXPERIMENTS = self.root, self.root / "experiments"
        self.current = patch.object(recorder, "current", return_value={"active_experiment":"EXP-942", "active_hypothesis":"HYP-042"})
        self.accounts = patch.object(recorder, "configured_account", side_effect=lambda p: "acct_1UImLoHtfwLSNjPz" if p == "P" else "acct_1UKhgZHtfw3izPe4")
        self.creds = patch.object(workflow.credentials, "require", side_effect=lambda _root, var: "sk_test_p" if var == "STRIPE_SECRET_KEY" else "sk_test_r")
        self.current.start(); self.accounts.start(); self.creds.start()

    def tearDown(self):
        self.creds.stop(); self.accounts.stop(); self.current.stop()
        recorder.ROOT, recorder.EXPERIMENTS = self.old_root, self.old_exps
        self.temp.cleanup()

    def run_workflow(self, mode="denied", **kwargs):
        mock = RefundMock(mode)
        result = workflow.run("EXP-942", "k-fixture", "k-d-refund", "k-p-control",
                              "http://127.0.0.1:9999", opener=mock,
                              allow_test_mode_mutation=True, approval_token="I_UNDERSTAND", **kwargs)
        return result, mock

    def test_denial_then_p_control_and_final_accounting(self):
        result, mock = self.run_workflow()
        self.assertEqual(result["d_status"], 404)
        self.assertEqual(result["p_control_status"], 200)
        self.assertEqual(result["final"]["amount_refunded"], 40)
        self.assertEqual(result["final"]["refund_ids"], ["re_p_mock"])
        self.assertEqual([x for x in mock.mutations if x == ("D", "/v1/refunds")].__len__(), 1)

    def test_d_uses_independent_secret_and_no_stripe_account(self):
        _, mock = self.run_workflow()
        d = [x for x in mock.calls if x[0] == "POST" and x[2] == "D"][0]
        self.assertNotIn("Stripe-account", {k.title() for k in d[3]})
        self.assertIn("X-Bug-Bounty", {k.title() for k in d[3]})

    def test_unexpected_d_success_stops_before_p_control(self):
        mock = RefundMock("d_success")
        with self.assertRaises(workflow.AuthorizationInvariantError):
            workflow.run("EXP-942", "a", "b", "c", "http://127.0.0.1:9999", opener=mock,
                         allow_test_mode_mutation=True, approval_token="I_UNDERSTAND")
        self.assertNotIn(("P", "/v1/refunds"), mock.mutations)

    def test_d_timeout_reconciles_without_retry(self):
        mock = RefundMock("timeout")
        with self.assertRaises(recorder.AmbiguousOutcome):
            workflow.run("EXP-942", "a", "b", "c", "http://127.0.0.1:9999", opener=mock,
                         allow_test_mode_mutation=True, approval_token="I_UNDERSTAND")
        self.assertEqual(len([x for x in mock.calls if x[0] == "POST" and x[1] == "/v1/refunds" and x[2] == "D"]), 1)
        self.assertTrue(any(x[0] == "GET" for x in mock.calls))

    def test_inconsistent_accounting_stops(self):
        with self.assertRaises(recorder.AccountingInvariantError): self.run_workflow("inconsistent")

    def test_summary_redacts_client_secret_and_credentials(self):
        result, _ = self.run_workflow()
        output = json.dumps(result)
        self.assertNotIn("client_secret", output)
        self.assertNotIn("sk_test_", output)

    def test_evidence_collision_fails_closed(self):
        (self.exp / "responses" / "REQ-CA-REFUND-D.raw").write_bytes(b"immutable")
        with self.assertRaises(recorder.EvidenceCaptureError): self.run_workflow()

    def test_duplicate_keys_and_missing_gates_fail(self):
        with self.assertRaises(ValueError):
            workflow.run("EXP-942", "same", "same", "third", "http://127.0.0.1:9999", opener=RefundMock(),
                         allow_test_mode_mutation=True, approval_token="I_UNDERSTAND")
        with self.assertRaises(PermissionError):
            workflow.run("EXP-942", "a", "b", "c", "http://127.0.0.1:9999", opener=RefundMock(),
                         allow_test_mode_mutation=False, approval_token="I_UNDERSTAND")
        with self.assertRaises(PermissionError):
            workflow.run("EXP-942", "a", "b", "c", "http://127.0.0.1:9999", opener=RefundMock(),
                         allow_test_mode_mutation=True, approval_token="WRONG")

    def test_live_key_and_unsafe_host_fail(self):
        with patch.object(workflow.credentials, "require", side_effect=lambda _root, _var: "sk_live_bad"):
            with self.assertRaises(PermissionError):
                workflow.run("EXP-942", "a", "b", "c", "http://127.0.0.1:9999", opener=RefundMock(),
                             allow_test_mode_mutation=True, approval_token="I_UNDERSTAND")
        with self.assertRaises(ValueError):
            workflow.run("EXP-942", "a", "b", "c", "https://evil.example", opener=RefundMock(),
                         allow_test_mode_mutation=True, approval_token="I_UNDERSTAND")

    def test_endpoint_and_principal_restrictions(self):
        with self.assertRaises(ValueError):
            workflow._record(self.exp, {"request_records":[], "evidence_records":[]}, "REQ-X", "D", "GET",
                             "/v1/charges/ch_ca_mock", [], None, "http://127.0.0.1:9", "sk_test_r", 1, RefundMock())

    def test_fixture_reuse_is_rejected(self):
        prior = self.root / "experiments" / "EXP-941"
        prior.mkdir()
        (prior / "experiment.json").write_text(json.dumps({"id":"EXP-941", "payment_intent_id":"pi_ca_mock",
                                                              "charge_id":"ch_ca_mock"}))
        with self.assertRaises(PermissionError): self.run_workflow()


if __name__ == "__main__": unittest.main()
