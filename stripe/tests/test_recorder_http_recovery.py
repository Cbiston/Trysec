import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
import recorder


class FakeResponse:
    def __init__(self, status, body, content_type="application/json"):
        self.status = status
        self._body = body
        self.headers = {"Content-Type": content_type, "Stripe-Request-Id": "req_fixture"}

    def __enter__(self): return self
    def __exit__(self, *_): return False
    def read(self): return self._body


class RecorderHttpRecoveryTests(unittest.TestCase):
    def test_http_statuses_are_completed_responses(self):
        for status in (200, 400, 404, 500):
            response = FakeResponse(status, json.dumps({"status": status}).encode())
            raw, got_status, content_type, headers = recorder.fetch_response(Mock(return_value=response), object())
            self.assertEqual((raw, got_status, content_type), (response._body, status, "application/json"))
            self.assertEqual(headers["Stripe-Request-Id"], "req_fixture")

    def test_http_error_body_is_a_completed_response(self):
        error = urllib.error.HTTPError("https://api.stripe.test", 404, "missing", {"Content-Type": "application/json"}, None)
        error.read = lambda: b'{"error":"missing"}'
        raw, status, content_type, headers = recorder.fetch_response(Mock(side_effect=error), object())
        self.assertEqual((raw, status, content_type), (b'{"error":"missing"}', 404, "application/json"))
        self.assertEqual(headers, {"Content-Type": "application/json"})

    def test_transport_failure_is_not_a_response(self):
        with self.assertRaises(TimeoutError):
            recorder.fetch_response(Mock(side_effect=TimeoutError("offline fixture")), object())

    def test_recovery_reports_uncertainty_and_never_replays(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        experiment = root / "experiments" / "EXP-032"
        (experiment / "requests").mkdir(parents=True)
        (experiment / "experiment.json").write_text(json.dumps({"id": "EXP-032", "lifecycle": "interrupted"}), encoding="utf-8")
        request = experiment / "requests" / "REQ-011.json"
        request.write_text(json.dumps({"request_id": "REQ-011", "state": "interrupted", "response_missing": True}), encoding="utf-8")
        original_experiments, original_append, original_atomic = recorder.EXPERIMENTS, recorder.append_journal, recorder.atomic_json
        original_urlopen = recorder.urllib.request.urlopen
        try:
            recorder.EXPERIMENTS = root / "experiments"
            recorder.append_journal = lambda *args, **kwargs: None
            calls = []
            recorder.urllib.request.urlopen = lambda *args, **kwargs: calls.append(args)
            recorder.recover("EXP-032")
            self.assertEqual(calls, [])
            saved = json.loads(request.read_text())
            self.assertFalse(saved["recovery"]["committed_response"])
            self.assertEqual(saved["recovery"]["recommended_action"], "human_review_before_any_deliberate_continuation; no_automatic_replay")
        finally:
            recorder.EXPERIMENTS, recorder.append_journal, recorder.atomic_json = original_experiments, original_append, original_atomic
            recorder.urllib.request.urlopen = original_urlopen


if __name__ == "__main__": unittest.main()
