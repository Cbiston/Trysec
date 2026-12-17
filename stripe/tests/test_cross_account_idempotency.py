import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bin"))
import recorder
import cross_account_idempotency as workflow


class FakeResponse:
    def __init__(self, status, body, request_id):
        self.status = status
        self.headers = {"Content-Type": "application/json", "Request-Id": request_id}
        self._body = json.dumps(body).encode()
    def __enter__(self): return self
    def __exit__(self, *_): return False
    def read(self): return self._body


class CrossAccountMock:
    def __init__(self, mode="normal"):
        self.mode = mode
        self.reversal_id = "trr_fixture"
        self.reversals = []
        self.post_keys = []
        self.calls = []
    def __call__(self, req, timeout=30):
        path = req.full_url.split("/", 3)[-1]
        path = "/" + path.split("?", 1)[0]
        method = req.get_method()
        principal = "R" if req.headers.get("Authorization", "").endswith("r") else "P"
        key = req.headers.get("Idempotency-key") or req.headers.get("Idempotency-Key")
        self.calls.append((method, path, principal, key))
        if self.mode == "timeout" and method == "POST" and path.endswith("/reversals") and principal == "P":
            raise TimeoutError("mock timeout")
        if method == "POST" and path == "/v1/transfers":
            return FakeResponse(200, {"id":"tr_fixture","object":"transfer","amount":100,"currency":"usd","destination":"acct_1UMQMNHtfwRVuouo","livemode":False}, "req_fixture")
        if method == "POST" and path.endswith("/reversals"):
            if principal == "R":
                if self.mode == "disclose" and key == "key-p":
                    return FakeResponse(200, {"id":self.reversal_id,"amount":60,"transfer":"tr_fixture"}, "req_r_disclose")
                return FakeResponse(404, {"error":{"type":"invalid_request_error","code":"resource_missing"}}, "req_r")
            self.post_keys.append(key)
            rid = "trr_duplicate" if self.mode == "duplicate" and len(self.post_keys) > 1 else self.reversal_id
            if not self.reversals:
                self.reversals.append({"id":rid,"amount":60,"transfer":"tr_fixture","object":"transfer_reversal"})
            return FakeResponse(200, {"id":rid,"amount":60,"transfer":"tr_fixture"}, "req_p_"+str(len(self.post_keys)))
        if method == "GET" and path.endswith("/reversals/trr_fixture"):
            obj = self.reversals[0] if self.reversals else {"id":"trr_fixture","amount":0,"transfer":"tr_fixture"}
            if self.mode == "inconsistent": obj = {**obj, "amount":59}
            return FakeResponse(200, obj, "req_state_obj")
        if method == "GET" and path.endswith("/reversals"):
            return FakeResponse(200, {"data":list(self.reversals)}, "req_state_list")
        if method == "GET" and path.endswith("/transfers/tr_fixture"):
            if self.mode == "missing_state":
                return FakeResponse(200, {"id":"tr_fixture","amount":100}, "req_state_transfer")
            total = sum(x["amount"] for x in self.reversals)
            if self.mode == "inconsistent": total = 120
            return FakeResponse(200, {"id":"tr_fixture","object":"transfer","amount":100,"amount_reversed":total,"reversed":False,"account":"acct_1UImLoHtfwLSNjPz"}, "req_state_transfer")
        raise AssertionError((method, path, principal, key))


class CrossAccountWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.exp = self.root / "experiments" / "EXP-900"
        for name in ("requests", "responses", "post-state", "derived"):
            (self.exp / name).mkdir(parents=True, exist_ok=True)
        (self.exp / "experiment.json").write_text(json.dumps({"id":"EXP-900","lifecycle":"active","request_records":[],"evidence_records":[]}))
        (self.exp / "journal.jsonl").write_text("")
        self.old = recorder.ROOT, recorder.EXPERIMENTS
        recorder.ROOT, recorder.EXPERIMENTS = self.root, self.root / "experiments"
        self.current = patch.object(recorder, "current", return_value={"active_experiment":"EXP-900","active_hypothesis":"HYP-TEST"})
        self.creds = patch.object(workflow.credentials, "require", side_effect=lambda *_args: "sk_test_p" if _args[-1] == "STRIPE_SECRET_KEY" else "sk_test_r")
        self.current.start(); self.creds.start()
    def tearDown(self):
        self.creds.stop(); self.current.stop(); recorder.ROOT, recorder.EXPERIMENTS = self.old; self.temp.cleanup()
    def execute(self, mode="normal"):
        mock = CrossAccountMock(mode)
        result = workflow.run("EXP-900", "fixture-key", "key-p", "key-r", "http://127.0.0.1:9999", opener=mock, allow_test_mode_mutation=True)
        return result, mock
    def test_same_key_replay_p_and_both_r_controls_are_rejected(self):
        result, mock = self.execute()
        self.assertEqual(result["p_first_status"], 200)
        self.assertEqual(result["p_replay_status"], 200)
        self.assertEqual(result["r_same_key_status"], 404)
        self.assertEqual(result["r_fresh_key_status"], 404)
        self.assertEqual(result["final"]["amount_reversed"], 60)
        self.assertEqual(result["final"]["reversal_ids"], ["trr_fixture"])
        self.assertEqual(len([x for x in mock.calls if x[0] == "POST"]), 5)
        records=list((self.exp/"requests").glob("REQ-*.json"))
        self.assertEqual(len(records), 5)
        self.assertTrue(all("sk_test_" not in p.read_text() for p in records))
    def test_r_cannot_receive_p_reversal_response(self):
        with self.assertRaises(workflow.AuthorizationInvariantError): self.execute("disclose")
    def test_duplicate_reversal_creation_is_rejected(self):
        with self.assertRaises(recorder.AccountingInvariantError): self.execute("duplicate")
    def test_timeout_is_ambiguous_and_not_retried(self):
        with self.assertRaises(recorder.AmbiguousOutcome): self.execute("timeout")
        records=list((self.exp/"requests").glob("REQ-*.json"))
        ambiguous=[json.loads(p.read_text()) for p in records if json.loads(p.read_text()).get("outcome")=="ambiguous"]
        self.assertTrue(ambiguous); self.assertEqual(ambiguous[0]["attempts"], 1)
    def test_missing_authoritative_state_stops(self):
        with self.assertRaises(recorder.AccountingInvariantError): self.execute("missing_state")
    def test_inconsistent_authoritative_state_stops(self):
        with self.assertRaises(recorder.AccountingInvariantError): self.execute("inconsistent")
    def test_endpoint_and_principal_are_fixed(self):
        with self.assertRaises(ValueError): workflow._record_request(self.exp,"REQ-001","P","/v1/customers",["amount=60"],"k","http://127.0.0.1:1",1,lambda *_:None)
        with self.assertRaises(PermissionError): workflow._record_request(self.exp,"REQ-002","C","/v1/transfers/tr_fixture/reversals",["amount=60"],"k","http://127.0.0.1:1",1,lambda *_:None)


if __name__ == "__main__": unittest.main()
