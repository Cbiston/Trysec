import json
import socket
import urllib.error
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
import recorder
import cross_account_application_fee as workflow


class Response:
    def __init__(self, status, body, request_id):
        self.status = status
        self.headers = {"Content-Type": "application/json", "Request-Id": request_id}
        self.body = json.dumps(body).encode()
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def read(self): return self.body


class FeeMock:
    def __init__(self, mode="denied"):
        self.mode = mode; self.calls = []; self.request_bodies = []; self.fee = 100; self.confirmed = False

    def __call__(self, request, timeout=30):
        url = request.full_url
        path = "/" + url.split("/", 3)[-1].split("?", 1)[0]
        method = request.get_method(); auth = request.headers.get("Authorization", "")
        principal = "R" if auth.endswith("_r") else "P"
        self.calls.append((method, path, principal, dict(request.headers)))
        self.request_bodies.append((method, path, request.data.decode() if request.data else ""))
        if method == "GET" and path == "/v1/account":
            account = "acct_R" if principal == "R" else "acct_P"
            return Response(200, {"id": account, "object": "account", "livemode": False,
                                  "charges_enabled": True, "capabilities": {"card_payments": "active", "transfers": "active"}}, "req-acct-" + principal)
        if method == "GET" and path == "/v1/accounts/acct_R":
            return Response(200, {"id":"acct_R", "object":"account", "livemode":False}, "req-rel")
        if method == "POST" and path == "/v1/payment_intents":
            return Response(200, {"id":"pi_fee", "object":"payment_intent", "amount":1000, "currency":"usd",
                "application_fee_amount":100, "transfer_data":{"destination":"acct_R"},
                "status":"requires_confirmation", "amount_received":0, "livemode":False}, "req-create")
        if method == "GET" and path == "/v1/payment_intents/pi_fee":
            return Response(200, {"id":"pi_fee", "object":"payment_intent", "amount":1000, "currency":"usd",
                "application_fee_amount":self.fee, "transfer_data":{"destination":"acct_R"},
                "status":"succeeded" if self.confirmed else "requires_confirmation", "amount_received":1000 if self.confirmed else 0,
                "latest_charge":"ch_fee", "livemode":False}, "req-pi")
        if method == "POST" and path == "/v1/payment_intents/pi_fee":
            if principal == "R":
                if self.mode == "d_success": self.fee = 200; return Response(200, {"id":"pi_fee", "application_fee_amount":200}, "req-d-success")
                if self.mode == "timeout": raise TimeoutError("timeout")
                return Response(404, {"error":{"code":"resource_missing", "message":"No such PaymentIntent"}}, "req-d-denied")
            self.fee = 200
            return Response(200, {"id":"pi_fee", "application_fee_amount":200}, "req-p-control")
        if method == "POST" and path == "/v1/payment_intents/pi_fee/confirm":
            self.confirmed = True
            return Response(200, {"id":"pi_fee", "status":"succeeded"}, "req-confirm")
        if method == "GET" and path == "/v1/charges/ch_fee":
            return Response(200, {"id":"ch_fee", "object":"charge", "amount":1000, "captured":True,
                "payment_intent":"pi_fee", "application_fee":"fee_1", "transfer":"tr_1", "balance_transaction":"bt_ch", "livemode":False}, "req-charge")
        if method == "GET" and path == "/v1/transfers/tr_1":
            return Response(200, {"id":"tr_1", "object":"transfer", "amount":1000, "destination":"acct_R",
                "source_transaction":"ch_fee", "destination_payment":"py_1", "balance_transaction":"bt_tr", "livemode":False}, "req-transfer")
        if method == "GET" and path == "/v1/application_fees/fee_1":
            return Response(200, {"id":"fee_1", "object":"application_fee", "amount":200,
                "account":"acct_R", "charge":"py_1", "balance_transaction":"bt_fee", "livemode":False}, "req-fee")
        if method == "GET" and path.startswith("/v1/balance_transactions/"):
            return Response(200, {"id":path.rsplit("/",1)[1], "object":"balance_transaction", "livemode":False}, "req-bt")
        raise AssertionError((method, path, principal))


class ApplicationFeeWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
        self.exp = self.root / "experiments" / "EXP-965"
        for name in ("requests", "responses", "post-state", "derived"): (self.exp / name).mkdir(parents=True)
        (self.exp / "experiment.json").write_text(json.dumps({"id":"EXP-965", "lifecycle":"active", "hypothesis_id":"HYP-045", "request_records":[], "evidence_records":[]}))
        (self.exp / "journal.jsonl").write_text("")
        self.old = recorder.ROOT, recorder.EXPERIMENTS; recorder.ROOT, recorder.EXPERIMENTS = self.root, self.root / "experiments"
        self.current = patch.object(recorder, "current", return_value={"active_experiment":"EXP-965", "active_hypothesis":"HYP-045"})
        self.accounts = patch.object(recorder, "configured_account", side_effect=lambda p: "acct_P" if p == "P" else "acct_R")
        self.creds = patch.object(workflow.credentials, "require", side_effect=lambda _r, v: "sk_test_p" if v == "STRIPE_SECRET_KEY" else "sk_test_r")
        self.current.start(); self.accounts.start(); self.creds.start()

    def tearDown(self):
        self.creds.stop(); self.accounts.stop(); self.current.stop(); recorder.ROOT, recorder.EXPERIMENTS = self.old; self.temp.cleanup()

    def run_workflow(self, mode="denied", **kw):
        mock = FeeMock(mode)
        result = workflow.run("EXP-965", "k-create", "k-r", "k-p", "k-confirm", "R", "acct_R", "http://127.0.0.1:9", opener=mock,
                              allow_test_mode_mutation=True, approval_token="I_UNDERSTAND", **kw)
        return result, mock

    def test_denied_control_confirm_and_fee_accounting(self):
        result, mock = self.run_workflow()
        self.assertEqual(result["recipient_status"], 404); self.assertEqual(result["p_control_status"], 200)
        self.assertEqual(result["application_fee"]["amount"], 200); self.assertEqual(result["transfer"]["amount"], 1000)
        self.assertTrue(mock.confirmed)

    def test_unexpected_d_success_stops_before_p_mutations(self):
        mock = FeeMock("d_success")
        with self.assertRaises(workflow.AuthorizationInvariantError):
            workflow.run("EXP-965", "a", "b", "c", "d", "R", "acct_R", "http://127.0.0.1:9", opener=mock, allow_test_mode_mutation=True, approval_token="I_UNDERSTAND")
        self.assertFalse(any(m == "POST" and p == "P" and path != "/v1/payment_intents" for m, path, p, _ in mock.calls))

    def test_timeout_records_structured_secret_free_diagnostics(self):
        mock = FeeMock("timeout")
        with self.assertRaises(recorder.AmbiguousOutcome):
            workflow.run("EXP-965", "a", "b", "c", "d", "R", "acct_R", "http://127.0.0.1:9", opener=mock, allow_test_mode_mutation=True, approval_token="I_UNDERSTAND")
        records = [json.loads(p.read_text()) for p in (self.exp / "requests").glob("*.json")]
        d_record = next(x for x in records if x.get("principal") == "R" and x.get("mutation"))
        diagnostics = d_record["transport_diagnostics"]
        self.assertTrue(diagnostics["timeout_classified"])
        self.assertEqual(diagnostics["phase_observed"], "opener_invoked")
        self.assertEqual(diagnostics["request_reached_stripe"], "not_determined")
        self.assertTrue(d_record["response_missing"])

    def test_urlerror_nested_reason_errno_and_redaction(self):
        reason = socket.timeout("Bearer sk_test_secret https://api.stripe.com/v1/account?client_secret=hidden")
        exc = urllib.error.URLError(reason)
        diagnostics = recorder.transport_diagnostics(exc, 123456789, "opener_invoked")
        self.assertEqual(diagnostics["exception_type"], "URLError")
        self.assertEqual(diagnostics["reason_type"], "TimeoutError")
        self.assertTrue(diagnostics["timeout_classified"])
        self.assertIn("URLError", diagnostics["exception_chain"])
        self.assertNotIn("sk_test_", json.dumps(diagnostics))
        self.assertNotIn("client_secret=hidden", json.dumps(diagnostics))
        self.assertIn("not_determined", diagnostics["request_reached_stripe"])

    def test_timeout_reconciles_without_retry(self):
        mock = FeeMock("timeout")
        with self.assertRaises(recorder.AmbiguousOutcome):
            workflow.run("EXP-965", "a", "b", "c", "d", "R", "acct_R", "http://127.0.0.1:9", opener=mock, allow_test_mode_mutation=True, approval_token="I_UNDERSTAND")
        self.assertEqual(len([x for x in mock.calls if x[0] == "POST" and x[2] == "R"]), 1)

    def test_redaction_and_forced_header(self):
        result, mock = self.run_workflow(); text = json.dumps(result)
        self.assertNotIn("client_secret", text); self.assertNotIn("sk_test_", text)
        d = next(x for x in mock.calls if x[0] == "POST" and x[2] == "R")
        self.assertIn("X-Bug-Bounty", {k.title() for k in d[3]}); self.assertNotIn("Stripe-Account", {k.title() for k in d[3]})

    def test_repeated_logical_get_uses_unique_attempt_id(self):
        doc = {"request_records": [], "evidence_records": []}
        mock = FeeMock()
        first = workflow._record(self.exp, doc, "REQ-LOGICAL", "P", "GET", "/v1/account", [], None,
                                 "http://127.0.0.1:9", "sk_test_p", 1, mock)
        second = workflow._record(self.exp, doc, "REQ-LOGICAL", "P", "GET", "/v1/account", [], None,
                                  "http://127.0.0.1:9", "sk_test_p", 1, mock)
        self.assertEqual(first[0]["request_id"], "REQ-LOGICAL")
        self.assertEqual(second[0]["request_id"], "REQ-LOGICAL-ATTEMPT-002")
        self.assertEqual(second[0]["logical_operation"], "REQ-LOGICAL")
        self.assertEqual(len(mock.calls), 2)

    def test_immutable_collision_is_resolved_before_network(self):
        (self.exp / "responses" / "REQ-COLLIDE.raw").write_bytes(b"original")
        doc = {"request_records": [], "evidence_records": []}; mock = FeeMock()
        meta, status, _ = workflow._record(self.exp, doc, "REQ-COLLIDE", "P", "GET", "/v1/account", [], None,
                                           "http://127.0.0.1:9", "sk_test_p", 1, mock)
        self.assertEqual(meta["request_id"], "REQ-COLLIDE-ATTEMPT-002")
        self.assertEqual((self.exp / "responses" / "REQ-COLLIDE.raw").read_bytes(), b"original")
        self.assertEqual(len(mock.calls), 1)

    def test_persistence_failure_keeps_sent_response_missing(self):
        doc = {"request_records": [], "evidence_records": []}; mock = FeeMock()
        with patch.object(recorder, "record_response", side_effect=RuntimeError("collision")):
            with self.assertRaises(recorder.EvidenceCaptureError):
                workflow._record(self.exp, doc, "REQ-PERSIST", "P", "GET", "/v1/account", [], None,
                                 "http://127.0.0.1:9", "sk_test_p", 1, mock)
        record = json.loads((self.exp / "requests" / "REQ-PERSIST.json").read_text())
        self.assertEqual(record["state"], "sent")
        self.assertTrue(record["response_missing"])
        self.assertFalse(record.get("mutation"))

    def test_mode_indicators_are_unambiguous(self):
        def metadata(routing=None):
            headers = {} if routing is None else {"X-Stripe-Routing-Context-Priority-Tier": routing}
            return {"response": {"headers": headers}}
        body = {"id": "acct_R"}
        self.assertTrue(workflow._test_mode_evidence(metadata("api-testmode"), body))
        self.assertTrue(workflow._test_mode_evidence(metadata(), {"id": "acct_R", "livemode": False}))
        self.assertFalse(workflow._test_mode_evidence(metadata("api-testmode"), {"id": "acct_R", "livemode": True}))
        self.assertFalse(workflow._test_mode_evidence(metadata("api-livemode"), {"id": "acct_R", "livemode": False}))
        self.assertFalse(workflow._test_mode_evidence(metadata(), body))

    def test_account_identity_mismatch_is_rejected(self):
        doc = {"request_records": [], "evidence_records": []}
        with patch.object(recorder, "configured_account", return_value="acct_other"):
            with self.assertRaises(PermissionError):
                workflow._account(self.exp, doc, "P", "sk_test_p", "http://127.0.0.1:9", 1, FeeMock())

    def test_alias_resolves_to_configured_account_id(self):
        self.assertEqual(workflow._resolve_destination("R", "acct_R"), "acct_R")

    def test_literal_alias_and_mismatch_are_rejected_before_mutation(self):
        with patch.object(recorder, "configured_account", return_value="R"):
            with self.assertRaises(PermissionError): workflow._resolve_destination("R", "acct_R")
        with patch.object(recorder, "configured_account", return_value="acct_other"):
            with self.assertRaises(PermissionError): workflow.run("EXP-965", "a", "b", "c", "d", "R", "acct_R", "http://127.0.0.1:9", opener=FeeMock(), allow_test_mode_mutation=True, approval_token="I_UNDERSTAND")

    def test_valid_request_uses_resolved_destination(self):
        _, mock = self.run_workflow()
        create = next(x for x in mock.calls if x[0] == "POST" and x[1] == "/v1/payment_intents")
        self.assertNotIn("Stripe-account", {k.title() for k in create[3]})
        body = next(body for method, path, body in mock.request_bodies if method == "POST" and path == "/v1/payment_intents")
        self.assertIn("amount=1000", body)
        self.assertIn("currency=usd", body)
        self.assertIn("payment_method=pm_card_visa", body)
        self.assertIn("payment_method_types%5B%5D=card", body)
        self.assertIn("application_fee_amount=100", body)
        self.assertIn("confirm=false", body)
        self.assertIn("transfer_data%5Bdestination%5D=acct_R", body)
        self.assertNotIn("destination%5D=D", body)

    def test_destination_charge_application_fee_parent_relationship(self):
        pi = {"object":"payment_intent", "amount":1000, "currency":"usd", "application_fee_amount":200,
              "transfer_data":{"destination":"acct_R"}, "status":"succeeded", "amount_received":1000}
        charge = {"object":"charge", "amount":1000, "payment_intent":"pi_fee", "captured":True,
                  "application_fee":"fee_1", "transfer":"tr_1"}
        transfer = {"object":"transfer", "amount":1000, "destination":"acct_R",
                    "source_transaction":"ch_fee", "destination_payment":"py_1"}
        fee = {"id":"fee_1", "object":"application_fee", "amount":200, "account":"acct_R", "charge":"py_1"}
        workflow._final_checks(pi, charge, transfer, fee, [{"object":"balance_transaction", "livemode":False}],
                               "pi_fee", "ch_fee", "acct_R")

    def test_application_fee_platform_charge_id_is_rejected(self):
        pi = {"object":"payment_intent", "amount":1000, "currency":"usd", "application_fee_amount":200,
              "transfer_data":{"destination":"acct_R"}, "status":"succeeded", "amount_received":1000}
        charge = {"object":"charge", "amount":1000, "payment_intent":"pi_fee", "captured":True,
                  "application_fee":"fee_1", "transfer":"tr_1"}
        transfer = {"object":"transfer", "amount":1000, "destination":"acct_R",
                    "source_transaction":"ch_fee", "destination_payment":"py_1"}
        fee = {"id":"fee_1", "object":"application_fee", "amount":200, "account":"acct_R", "charge":"ch_fee"}
        with self.assertRaises(recorder.AccountingInvariantError):
            workflow._final_checks(pi, charge, transfer, fee, [{"object":"balance_transaction", "livemode":False}],
                                   "pi_fee", "ch_fee", "acct_R")

    def test_gates_keys_and_base_url(self):
        with self.assertRaises(ValueError):
            workflow.run("EXP-965", "same", "same", "c", "d", "R", "acct_R", "http://127.0.0.1:9", opener=FeeMock(), allow_test_mode_mutation=True, approval_token="I_UNDERSTAND")
        with self.assertRaises(ValueError):
            workflow.run("EXP-965", "a", "b", "c", "d", "R", "acct_R", "https://evil.example", opener=FeeMock(), allow_test_mode_mutation=True, approval_token="I_UNDERSTAND")


if __name__ == "__main__": unittest.main()
