import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
import recorder
import payment_refund_integrity as workflow


class Response:
    def __init__(self, status, body, request_id):
        self.status = status
        self.headers = {"Content-Type": "application/json", "Request-Id": request_id}
        self.body = json.dumps(body).encode()
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def read(self): return self.body


class RefundMock:
    def __init__(self, mode="normal"):
        self.mode = mode
        self.refunds = []
        self.calls = []

    def __call__(self, request, timeout=30):
        path = "/" + request.full_url.split("/", 3)[-1].split("?", 1)[0]
        query = request.full_url.split("?", 1)[1] if "?" in request.full_url else ""
        method = request.get_method()
        self.calls.append((method, path, request.headers.get("Idempotency-key"), query))
        if self.mode == "timeout" and method == "POST" and path == "/v1/refunds" and len(self.refunds) == 1:
            raise TimeoutError("mock transport timeout")
        if method == "POST" and path == "/v1/payment_intents":
            return Response(200, {"id":"pi_mock", "object":"payment_intent", "client_secret":"pi_mock_secret", "amount":100,
                                  "amount_received":100, "status":"succeeded", "livemode":False,
                                  "latest_charge":"ch_mock"}, "req_create")
        if method == "POST" and path == "/v1/refunds":
            body = {"id":"re_mock", "object":"refund", "amount":60,
                    "status":"succeeded", "charge":"ch_mock", "payment_intent":"pi_mock"}
            if len(self.refunds) == 0:
                self.refunds.append(body)
                return Response(200, body, "req_refund_1")
            if self.mode == "second_success":
                body = {**body, "id":"re_mock_2", "amount":50}
                self.refunds.append(body)
                return Response(200, body, "req_refund_2")
            return Response(400, {"error":{"code":"amount_too_large"}}, "req_refund_2")
        if method == "GET" and path == "/v1/payment_intents/pi_mock":
            return Response(200, {"id":"pi_mock", "object":"payment_intent", "client_secret":"pi_mock_secret", "amount":100,
                                  "amount_received":100, "status":"succeeded", "livemode":False,
                                  "latest_charge":"ch_mock"}, "req_pi")
        if method == "GET" and path == "/v1/charges/ch_mock":
            amount = sum(x["amount"] for x in self.refunds)
            if self.mode == "inconsistent": amount = 120
            return Response(200, {"id":"ch_mock", "object":"charge", "amount":100,
                                  "amount_refunded":amount, "refunded":amount == 100,
                                  "payment_intent":"pi_mock"}, "req_charge")
        if method == "GET" and path == "/v1/refunds":
            return Response(200, {"object":"list", "data":list(self.refunds)}, "req_list")
        if method == "GET" and path.startswith("/v1/refunds/"):
            refund_id = path.rsplit("/", 1)[1]
            return Response(200, next(x for x in self.refunds if x["id"] == refund_id), "req_refund_get")
        raise AssertionError((method, path, query))


class PaymentRefundWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.exp = self.root / "experiments" / "EXP-941"
        for name in ("requests", "responses", "post-state", "derived"):
            (self.exp / name).mkdir(parents=True)
        (self.exp / "experiment.json").write_text(json.dumps({"id":"EXP-941", "lifecycle":"active", "request_records":[], "evidence_records":[]}))
        (self.exp / "journal.jsonl").write_text("")
        self.old = recorder.ROOT, recorder.EXPERIMENTS
        recorder.ROOT, recorder.EXPERIMENTS = self.root, self.root / "experiments"
        self.current = patch.object(recorder, "current", return_value={"active_experiment":"EXP-941", "active_hypothesis":"HYP-041"})
        self.current.start()

    def tearDown(self):
        self.current.stop()
        recorder.ROOT, recorder.EXPERIMENTS = self.old
        self.temp.cleanup()

    def run_workflow(self, mode="normal", **kwargs):
        return workflow.run("EXP-941", "k-create", "k-refund-1", "k-refund-2",
                            base_url="http://127.0.0.1:9999", opener=RefundMock(mode),
                            secret="sk_test_local", allow_test_mode_mutation=True, **kwargs)

    def test_success_and_over_refund_rejection(self):
        result = self.run_workflow()
        self.assertEqual(result["second_status"], 400)
        self.assertEqual(result["final"]["charge"]["amount_refunded"], 60)
        self.assertEqual(len(result["final"]["refund_objects"]), 1)

    def test_summary_does_not_expose_client_secret(self):
        result = self.run_workflow()
        serialized = json.dumps(result)
        self.assertNotIn("client_secret", serialized)
        self.assertNotIn("sk_test_local", serialized)

    def test_unexpected_second_success_is_rejected(self):
        with self.assertRaises(recorder.AccountingInvariantError): self.run_workflow("second_success")

    def test_inconsistent_accounting_is_rejected(self):
        with self.assertRaises(recorder.AccountingInvariantError): self.run_workflow("inconsistent")

    def test_ambiguous_mutation_is_not_retried(self):
        with self.assertRaises(recorder.AmbiguousOutcome): self.run_workflow("timeout", timeout=0.1)
        records = [json.loads(p.read_text()) for p in (self.exp / "requests").glob("*.json")]
        ambiguous = [x for x in records if x.get("outcome") == "ambiguous"]
        self.assertEqual(len(ambiguous), 1)
        self.assertEqual(ambiguous[0]["attempts"], 1)

    def test_evidence_collision_fails_closed(self):
        (self.exp / "responses" / "REQ-REFUND-FIRST.raw").write_bytes(b"immutable")
        with self.assertRaises(recorder.EvidenceCaptureError): self.run_workflow()

    def test_gate_and_unique_keys_are_required(self):
        with self.assertRaises(ValueError):
            workflow.run("EXP-941", "same", "same", "third", base_url="http://127.0.0.1:9", secret="sk_test_local", allow_test_mode_mutation=True)
        with self.assertRaises(PermissionError):
            workflow.run("EXP-941", "a", "b", "c", base_url="https://api.stripe.com", secret="sk_test_local", allow_test_mode_mutation=False)


if __name__ == "__main__": unittest.main()
