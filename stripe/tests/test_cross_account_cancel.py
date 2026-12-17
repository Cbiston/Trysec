import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
import recorder
import cross_account_cancel as workflow


class Response:
    def __init__(self, status, body, request_id):
        self.status = status
        self.headers = {"Content-Type": "application/json", "Request-Id": request_id}
        self.body = json.dumps(body).encode()
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def read(self): return self.body


class CancelMock:
    def __init__(self, mode="denied"):
        self.mode = mode; self.calls = []; self.mutations = []; self.cancelled = False
    def __call__(self, request, timeout=30):
        path = "/" + request.full_url.split("/", 3)[-1].split("?", 1)[0]
        method = request.get_method(); principal = "D" if request.headers.get("Authorization", "").endswith("_d") else "P"
        self.calls.append((method, path, principal, dict(request.headers)))
        if method == "GET" and path == "/v1/account":
            aid = "acct_1UKhgZHtfw3izPe4" if principal == "D" else "acct_1UImLoHtfwLSNjPz"
            return Response(200, {"id": aid, "object": "account", "livemode": False}, "req_account_" + principal)
        if method == "POST" and path == "/v1/payment_intents":
            self.mutations.append((principal, path)); return Response(200, {"id":"pi_cancel_mock", "object":"payment_intent", "client_secret":"pi_secret_mock", "amount":100, "amount_received":0, "amount_capturable":100, "status":"requires_capture", "livemode":False, "latest_charge":"ch_cancel_mock"}, "req_create")
        if method == "POST" and path == "/v1/payment_intents/pi_cancel_mock/cancel":
            self.mutations.append((principal, path))
            if principal == "D":
                if self.mode == "d_success": self.cancelled=True; return Response(200, {"id":"pi_cancel_mock", "object":"payment_intent", "status":"canceled", "amount":100, "amount_received":0, "amount_capturable":0, "cancellation_reason":"requested_by_customer", "latest_charge":"ch_cancel_mock"}, "req_d_success")
                if self.mode == "timeout": raise TimeoutError("mock timeout")
                return Response(404, {"error":{"code":"resource_missing","message":"No such payment_intent"}}, "req_d_denied")
            self.cancelled=True; return Response(200, {"id":"pi_cancel_mock", "object":"payment_intent", "status":"canceled", "amount":100, "amount_received":0, "amount_capturable":0, "cancellation_reason":"requested_by_customer", "latest_charge":"ch_cancel_mock"}, "req_p_control")
        if method == "GET" and path == "/v1/payment_intents/pi_cancel_mock":
            body = ({"id":"pi_cancel_mock", "object":"payment_intent", "status":"canceled", "amount":100, "amount_received":0, "amount_capturable":0, "cancellation_reason":"requested_by_customer", "livemode":False, "latest_charge":"ch_cancel_mock"} if self.cancelled else {"id":"pi_cancel_mock", "object":"payment_intent", "status":"requires_capture", "amount":100, "amount_received":0, "amount_capturable":100, "livemode":False, "latest_charge":"ch_cancel_mock"})
            if self.mode == "inconsistent": body["amount_capturable"] = 40
            return Response(200, body, "req_pi")
        if method == "GET" and path == "/v1/charges/ch_cancel_mock":
            return Response(200, {"id":"ch_cancel_mock", "object":"charge", "amount":100, "captured":False, "amount_captured":0, "payment_intent":"pi_cancel_mock"}, "req_charge")
        raise AssertionError((method, path, principal))


class CrossAccountCancelTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.root=Path(self.temp.name); self.exp=self.root/"experiments"/"EXP-964"
        for name in ("requests","responses","post-state","derived"): (self.exp/name).mkdir(parents=True)
        (self.exp/"experiment.json").write_text(json.dumps({"id":"EXP-964","lifecycle":"active","hypothesis_id":"HYP-044","request_records":[],"evidence_records":[]})); (self.exp/"journal.jsonl").write_text("")
        self.old_root,self.old_exps=recorder.ROOT,recorder.EXPERIMENTS; recorder.ROOT,recorder.EXPERIMENTS=self.root,self.root/"experiments"
        self.current=patch.object(recorder,"current",return_value={"active_experiment":"EXP-964","active_hypothesis":"HYP-044"}); self.accounts=patch.object(recorder,"configured_account",side_effect=lambda p:"acct_1UImLoHtfwLSNjPz" if p=="P" else "acct_1UKhgZHtfw3izPe4"); self.creds=patch.object(workflow.credentials,"require",side_effect=lambda _r,v:"sk_test_p" if v=="STRIPE_SECRET_KEY" else "sk_test_d"); self.current.start(); self.accounts.start(); self.creds.start()
    def tearDown(self):
        self.creds.stop(); self.accounts.stop(); self.current.stop(); recorder.ROOT,recorder.EXPERIMENTS=self.old_root,self.old_exps; self.temp.cleanup()
    def run_workflow(self, mode="denied"):
        mock=CancelMock(mode); result=workflow.run("EXP-964","k-fixture","k-d-cancel","k-p-control","http://127.0.0.1:9999",opener=mock,allow_test_mode_mutation=True,approval_token="I_UNDERSTAND"); return result,mock
    def test_denied_then_p_control_and_final_state(self):
        result,mock=self.run_workflow(); self.assertEqual(result["d_status"],404); self.assertEqual(result["p_control_status"],200); self.assertEqual(result["final"]["payment_intent_status"],"canceled"); self.assertEqual(result["final"]["amount_capturable"],0); self.assertEqual(result["final"]["amount_received"],0); self.assertFalse(result["final"]["charge_captured"])
    def test_d_success_stops_before_control(self):
        mock=CancelMock("d_success")
        with self.assertRaises(workflow.AuthorizationInvariantError): workflow.run("EXP-964","a","b","c","http://127.0.0.1:9999",opener=mock,allow_test_mode_mutation=True,approval_token="I_UNDERSTAND")
        self.assertNotIn(("P","/v1/payment_intents/pi_cancel_mock/cancel"),mock.mutations)
    def test_timeout_reconciles_without_retry(self):
        mock=CancelMock("timeout")
        with self.assertRaises(recorder.AmbiguousOutcome): workflow.run("EXP-964","a","b","c","http://127.0.0.1:9999",opener=mock,allow_test_mode_mutation=True,approval_token="I_UNDERSTAND")
        self.assertEqual(len([x for x in mock.calls if x[0]=="POST" and x[2]=="D"]),1); self.assertGreaterEqual(len([x for x in mock.calls if x[0]=="GET"]),4)
    def test_inconsistent_state_fails_closed(self):
        with self.assertRaises(recorder.AccountingInvariantError): self.run_workflow("inconsistent")
    def test_redaction_and_no_stripe_account(self):
        result,mock=self.run_workflow(); self.assertNotIn("client_secret",json.dumps(result)); self.assertNotIn("sk_test_",json.dumps(result)); d=[x for x in mock.calls if x[0]=="POST" and x[2]=="D"][0]; self.assertNotIn("Stripe-account",{k.title() for k in d[3]}); self.assertIn("X-Bug-Bounty",{k.title() for k in d[3]})
    def test_gates_endpoint_and_fixture_reuse(self):
        with self.assertRaises(ValueError): workflow.run("EXP-964","same","same","third","http://127.0.0.1:9",opener=CancelMock(),allow_test_mode_mutation=True,approval_token="I_UNDERSTAND")
        with self.assertRaises(PermissionError): workflow.run("EXP-964","a","b","c","http://127.0.0.1:9",opener=CancelMock(),allow_test_mode_mutation=False,approval_token="I_UNDERSTAND")
        with self.assertRaises(ValueError): workflow.run("EXP-964","a","b","c","https://evil.example",opener=CancelMock(),allow_test_mode_mutation=True,approval_token="I_UNDERSTAND")
        prior=self.root/"experiments"/"EXP-963"; prior.mkdir(); (prior/"experiment.json").write_text(json.dumps({"id":"EXP-963","payment_intent_id":"pi_cancel_mock","charge_id":"ch_cancel_mock"}))
        with self.assertRaises(PermissionError): self.run_workflow()
    def test_live_key_and_endpoint_fail(self):
        with patch.object(workflow.credentials,"require",return_value="sk_live_bad"):
            with self.assertRaises(PermissionError): workflow.run("EXP-964","a","b","c","http://127.0.0.1:9",opener=CancelMock(),allow_test_mode_mutation=True,approval_token="I_UNDERSTAND")
        with self.assertRaises(ValueError): workflow._record(self.exp,{"request_records":[],"evidence_records":[]},"REQ-X","D","POST","/v1/not-payment-intents/pi_cancel_mock/cancel",[],"k","http://127.0.0.1:9","sk_test_d",1,CancelMock(),mutation=True)
    def test_evidence_collision_fails_closed(self):
        (self.exp/"responses"/"REQ-CA-CANCEL-D.raw").write_bytes(b"immutable")
        with self.assertRaises(recorder.EvidenceCaptureError): self.run_workflow()

if __name__ == "__main__": unittest.main()
