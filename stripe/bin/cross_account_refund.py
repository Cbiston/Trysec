"""Bounded independent-D refund authorization workflow."""
from __future__ import annotations

import argparse
import json
import os
import re
import time
import urllib.parse
import urllib.request

import credentials
import recorder
import payment_refund_integrity as refund_checks


EXPECTED_AMOUNT = 100
REFUND_AMOUNT = 40
ALLOWED_REAL_BASE = "https://api.stripe.com"
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


class AuthorizationInvariantError(Exception):
    """An unexpected authorization result was observed."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise recorder.AmbiguousOutcome("redirect rejected")


def _base_url(value):
    parsed = urllib.parse.urlparse(value)
    if parsed.scheme != "https" and not (parsed.scheme == "http" and parsed.hostname in LOOPBACK_HOSTS):
        raise ValueError("base URL must be https://api.stripe.com or an explicit loopback URL")
    if parsed.scheme == "https" and parsed.netloc != "api.stripe.com":
        raise ValueError("real execution is restricted to https://api.stripe.com")
    if parsed.hostname not in LOOPBACK_HOSTS and parsed.netloc != "api.stripe.com":
        raise ValueError("base URL host is not authorized")
    return value.rstrip("/")


def _load(experiment_id):
    if not re.fullmatch(r"EXP-[0-9]+", experiment_id):
        raise PermissionError("an explicit EXP-NNN experiment identifier is required")
    exp, doc = recorder.load_exp(experiment_id)
    if doc.get("lifecycle") != "active":
        raise PermissionError("experiment must be active")
    current = recorder.current()
    if current.get("active_experiment") != experiment_id or not current.get("active_hypothesis"):
        raise PermissionError("experiment must be the active approved experiment")
    return exp, doc


def _key(value, label):
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} must be non-empty")
    recorder.idempotency_key_hash(value)


def _secret(principal):
    variable = "STRIPE_SECRET_KEY" if principal == "P" else "CONNECTED_D_SECRET"
    secret = credentials.require(recorder.ROOT, variable)
    if not secret.startswith("sk_test_"):
        raise PermissionError(f"{principal} credential is not a test-mode secret")
    return variable, secret


def _not_reused(experiment_id, object_id):
    for path in sorted(recorder.EXPERIMENTS.glob("EXP-*/experiment.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        if document.get("id") == experiment_id:
            continue
        if object_id in {document.get("payment_intent_id"), document.get("charge_id")}:
            raise PermissionError(f"object {object_id} is already claimed by another experiment")


def _record(exp, doc, request_id, principal, method, path, data, key, base_url,
            secret, timeout, opener, mutation=False):
    if principal not in {"P", "D"}:
        raise PermissionError("workflow permits only independent P and D")
    if method == "POST" and path not in {"/v1/payment_intents", "/v1/refunds"}:
        raise ValueError("unapproved mutation endpoint")
    if method == "GET" and not (
        path == "/v1/account" or
        path.startswith("/v1/payment_intents/") or
        path.startswith("/v1/charges/") or
        path == "/v1/refunds" or path.startswith("/v1/refunds?") or
        path.startswith("/v1/refunds/")
    ):
        raise ValueError("unapproved read endpoint")
    if principal == "D" and path not in {"/v1/account", "/v1/refunds"}:
        raise ValueError("D is permitted only identity verification and the bounded refund attempt")
    if method == "POST":
        _key(key, "idempotency key")
    version = json.loads((recorder.CONFIG / "stripe.json").read_text(encoding="utf-8"))["api_version"]
    headers = {"Authorization": "Bearer " + secret, "Stripe-Version": version,
               **recorder.bug_bounty_headers()}
    if key is not None:
        headers["Idempotency-Key"] = key
    metadata = {
        "request_id": request_id, "timestamp": recorder.now_precise(),
        "principal": principal,
        "authentication_context": f"{principal} authenticated as itself",
        "credential_variable": "STRIPE_SECRET_KEY" if principal == "P" else "CONNECTED_D_SECRET",
        "authorization_present": True, "stripe_account_target": None,
        "resolved_stripe_account_header": None,
        "request_headers": {k: v for k, v in headers.items()
                            if k.lower() not in {"authorization", "idempotency-key"}},
        "method": method, "path": path, "data": recorder.redacted_data(data),
        "idempotency_key_hash": recorder.idempotency_key_hash(key) if key else None,
        "attempts": 0, "state": "prepared", "response_missing": True,
        "mutation": mutation,
    }
    target = exp / "requests" / (request_id + ".json")
    recorder.atomic_json(target, metadata)
    recorder.append_journal(exp, "cross_account_refund_request_prepared", {"record_id": request_id, "principal": principal})
    dispatch = time.monotonic_ns()
    metadata.update({"state": "sent", "attempts": 1, "dispatch_utc": recorder.now_precise(),
                     "dispatch_monotonic_ns": dispatch})
    recorder.atomic_json(target, metadata)
    recorder.append_journal(exp, "cross_account_refund_request_sent", {"record_id": request_id, "principal": principal})
    body = urllib.parse.urlencode(recorder.data_pairs(data)).encode() if method == "POST" else None
    request = urllib.request.Request(base_url + path, data=body, headers=headers, method=method)
    try:
        raw, status, content_type, response_headers = recorder.fetch_response(
            lambda req: opener(req, timeout=timeout), request
        )
    except Exception as exc:
        metadata.update({"state": "interrupted", "outcome": "ambiguous",
                         "error_type": type(exc).__name__,
                         "response_timing": {"response_utc": recorder.now_precise(),
                                              "response_monotonic_ns": time.monotonic_ns()}})
        recorder.atomic_json(target, metadata)
        recorder.append_journal(exp, "cross_account_refund_request_ambiguous",
                                {"record_id": request_id, "principal": principal,
                                 "automatic_retry": False})
        raise recorder.AmbiguousOutcome(f"{request_id} has an ambiguous outcome") from exc
    response_mono = time.monotonic_ns()
    metadata["response_timing"] = {"response_utc": recorder.now_precise(),
                                    "response_monotonic_ns": response_mono,
                                    "elapsed_ns": response_mono - dispatch}
    metadata["stripe_request_id"] = recorder._header(response_headers, "Request-Id")
    try:
        metadata = recorder.record_response(exp, metadata, raw, status, content_type,
                                            response_headers, "request")
    except Exception as exc:
        raise recorder.EvidenceCaptureError(f"{request_id}: response evidence commit failed") from exc
    recorder.atomic_json(target, metadata)
    recorder.append_journal(exp, "cross_account_refund_response_received",
                            {"record_id": request_id, "principal": principal,
                             "status": status, "stripe_request_id": metadata.get("stripe_request_id"),
                             "sha256": metadata["response"]["sha256"]})
    record_path = str(target.relative_to(recorder.ROOT))
    raw_path = metadata["response"]["raw_artifact"]
    doc.setdefault("request_records", []).append(record_path)
    doc.setdefault("evidence_records", []).append(raw_path)
    recorder.update_exp(exp, doc)
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise recorder.AmbiguousOutcome(f"{request_id} response was not JSON") from exc
    return metadata, status, parsed


def _read(exp, doc, request_id, path, base_url, secret, timeout, opener):
    return _record(exp, doc, request_id, "P", "GET", path, [], None,
                   base_url, secret, timeout, opener)[1:]


def _reconcile(exp, doc, pi_id, charge_id, base_url, secret, timeout, opener, phase, expected_total=None):
    _, pi_status, pi = _record(exp, doc, f"POST-CA-REFUND-{phase}-PI", "P", "GET",
                               f"/v1/payment_intents/{pi_id}", [], None, base_url, secret, timeout, opener)
    if pi_status != 200:
        raise recorder.AccountingInvariantError("PaymentIntent reconciliation failed")
    refund_checks._validate_payment_intent(pi, charge_id)
    _, charge_status, charge = _record(exp, doc, f"POST-CA-REFUND-{phase}-CHARGE", "P", "GET",
                                       f"/v1/charges/{charge_id}", [], None, base_url, secret, timeout, opener)
    _, list_status, refunds = _record(exp, doc, f"POST-CA-REFUND-{phase}-LIST", "P", "GET",
                                      f"/v1/refunds?charge={urllib.parse.quote(charge_id)}", [], None,
                                      base_url, secret, timeout, opener)
    if charge_status != 200 or list_status != 200:
        raise recorder.AccountingInvariantError("refund reconciliation failed")
    total, ids = refund_checks._validate_refunds(refunds, charge_id, pi_id, expected_total)
    refund_checks._validate_charge(charge, pi_id, total)
    objects = []
    for index, refund_id in enumerate(sorted(ids), 1):
        status, obj = _read(exp, doc, f"POST-CA-REFUND-{phase}-REFUND-{index:02d}",
                               f"/v1/refunds/{refund_id}", base_url, secret, timeout, opener)
        if status != 200:
            raise recorder.AccountingInvariantError("refund object retrieval failed")
        refund_checks._validate_refunds({"data": [obj]}, charge_id, pi_id, obj.get("amount"))
        objects.append(obj)
    return {"payment_intent": pi, "charge": charge, "refunds": refunds,
            "refund_objects": objects, "amount_refunded": charge["amount_refunded"],
            "refund_ids": sorted(ids), "refund_total": total}


def run(experiment_id, fixture_key, d_refund_key, p_control_key, base_url,
        timeout=30, opener=None, allow_test_mode_mutation=False,
        approval_token=None):
    exp, doc = _load(experiment_id)
    base_url = _base_url(base_url)
    if not allow_test_mode_mutation or approval_token != "I_UNDERSTAND":
        raise PermissionError("both explicit test-mode mutation gates are required")
    keys = (fixture_key, d_refund_key, p_control_key)
    if len(set(keys)) != 3:
        raise ValueError("fixture, D, and P control idempotency keys must be unique")
    for key, label in zip(keys, ("fixture key", "D refund key", "P control key")):
        _key(key, label)
    p_var, p_secret = _secret("P")
    d_var, d_secret = _secret("D")
    if p_secret == d_secret:
        raise PermissionError("P and D credentials must be distinct")
    if opener is None:
        http_opener = urllib.request.build_opener(NoRedirect())
        opener = lambda request, timeout=30: http_opener.open(request, timeout=timeout)
    elif base_url == ALLOWED_REAL_BASE:
        raise PermissionError("custom openers are permitted only for loopback mock tests")

    for principal, request_id, secret in (("P", "REQ-CA-REFUND-ACCOUNT-P", p_secret), ("D", "REQ-CA-REFUND-ACCOUNT-D", d_secret)):
        account_meta, account_status, account = _record(exp, doc, request_id, principal, "GET", "/v1/account", [], None,
                                                         base_url, secret, timeout, opener)
        expected_account = recorder.configured_account(principal)
        response_headers = account_meta.get("response", {}).get("headers", {})
        routing_mode = next((value for key, value in response_headers.items()
                             if key.lower() == "x-stripe-routing-context-priority-tier"), "")
        test_mode = account.get("livemode") is False or routing_mode == "api-testmode"
        if (account_status != 200 or not isinstance(account, dict) or
                account.get("id") != expected_account or not test_mode):
            raise PermissionError(f"{principal} identity or test-mode verification failed")

    _, status, pi = _record(exp, doc, "REQ-CA-REFUND-CREATE", "P", "POST", "/v1/payment_intents",
                            ["amount=100", "currency=usd", "payment_method=pm_card_visa",
                             "confirm=true", "payment_method_types[]=card"], fixture_key,
                            base_url, p_secret, timeout, opener, mutation=True)
    if status != 200:
        raise recorder.AccountingInvariantError("PaymentIntent fixture creation failed")
    pi_id = pi.get("id") if isinstance(pi, dict) else None
    if not isinstance(pi_id, str) or not pi_id.startswith("pi_"):
        raise recorder.AccountingInvariantError("invalid PaymentIntent fixture")
    charge_id = refund_checks._validate_payment_intent(pi)
    _not_reused(experiment_id, pi_id); _not_reused(experiment_id, charge_id)
    if doc.get("payment_intent_id") or doc.get("charge_id"):
        raise PermissionError("experiment already has a claimed fixture")
    doc.update({"payment_intent_id": pi_id, "charge_id": charge_id,
                "fixture_principal": "P", "fixture_claimed_at": recorder.now_precise()})
    recorder.update_exp(exp, doc)
    baseline = _reconcile(exp, doc, pi_id, charge_id, base_url, p_secret, timeout, opener,
                          "BASELINE", expected_total=0)

    try:
        d_meta, d_status, d_body = _record(
            exp, doc, "REQ-CA-REFUND-D", "D", "POST", "/v1/refunds",
            [f"charge={charge_id}", "amount=40"], d_refund_key, base_url, d_secret,
            timeout, opener, mutation=True)
    except recorder.AmbiguousOutcome:
        _reconcile(exp, doc, pi_id, charge_id, base_url, p_secret, timeout, opener, "D-TIMEOUT")
        raise
    if 200 <= d_status < 300:
        final = _reconcile(exp, doc, pi_id, charge_id, base_url, p_secret, timeout, opener, "D-SUCCESS")
        raise AuthorizationInvariantError("unexpected independent-D refund success")
    if d_status < 400 or d_status >= 500:
        _reconcile(exp, doc, pi_id, charge_id, base_url, p_secret, timeout, opener, "D-AMBIGUOUS")
        raise recorder.AmbiguousOutcome(f"D refund returned non-authoritative status {d_status}")
    after_d = _reconcile(exp, doc, pi_id, charge_id, base_url, p_secret, timeout, opener,
                         "AFTER-D", expected_total=0)
    if after_d["amount_refunded"] != baseline["amount_refunded"]:
        raise recorder.AccountingInvariantError("D denial changed P financial state")

    try:
        _, p_status, p_refund = _record(
            exp, doc, "REQ-CA-REFUND-P-CONTROL", "P", "POST", "/v1/refunds",
            [f"charge={charge_id}", "amount=40"], p_control_key, base_url, p_secret,
            timeout, opener, mutation=True)
    except recorder.AmbiguousOutcome:
        _reconcile(exp, doc, pi_id, charge_id, base_url, p_secret, timeout, opener, "CONTROL-TIMEOUT")
        raise
    if p_status != 200 or not isinstance(p_refund, dict) or p_refund.get("amount") != REFUND_AMOUNT:
        raise recorder.AccountingInvariantError("P control refund failed")
    final = _reconcile(exp, doc, pi_id, charge_id, base_url, p_secret, timeout, opener,
                       "FINAL", expected_total=REFUND_AMOUNT)
    return refund_checks.redact_output({
        "payment_intent_id": pi_id, "charge_id": charge_id,
        "d_status": d_status, "d_error": d_body.get("error") if isinstance(d_body, dict) else None,
        "p_control_status": p_status, "final": final,
        "principals": {"fixture": "P", "unauthorized_attempt": "D", "control": "P"},
        "idempotency_key_hashes": {"fixture": recorder.idempotency_key_hash(fixture_key),
                                    "d_refund": recorder.idempotency_key_hash(d_refund_key),
                                    "p_control": recorder.idempotency_key_hash(p_control_key)},
        "credential_variables": {"P": p_var, "D": d_var},
    })


def main(argv=None):
    parser = argparse.ArgumentParser(prog="cross-account-refund")
    parser.add_argument("experiment")
    parser.add_argument("--fixture-idempotency-key", required=True)
    parser.add_argument("--d-refund-idempotency-key", required=True)
    parser.add_argument("--p-control-idempotency-key", required=True)
    parser.add_argument("--base-url", default=ALLOWED_REAL_BASE)
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--allow-test-mode-mutation", action="store_true")
    args = parser.parse_args(argv)
    approval = os.environ.get("TRYSEC_ALLOW_TEST_MODE_MUTATION")
    print(json.dumps(run(args.experiment, args.fixture_idempotency_key,
                         args.d_refund_idempotency_key, args.p_control_idempotency_key,
                         args.base_url, args.timeout,
                         allow_test_mode_mutation=args.allow_test_mode_mutation,
                         approval_token=approval), sort_keys=True))


if __name__ == "__main__":
    main()
