"""Bounded independent-D capture authorization workflow for HYP-043."""
from __future__ import annotations

import argparse
import json
import os
import re
import time
import urllib.parse
import urllib.request

import credentials
import payment_refund_integrity as payment_checks
import recorder

EXPECTED_AMOUNT = 100
DEFAULT_CAPTURE_AMOUNT = 60
MIN_CAPTURE_AMOUNT = 50
PAYMENT_METHOD = "pm_card_visa"
REAL_BASE = "https://api.stripe.com"


class AuthorizationInvariantError(Exception):
    """An independent principal unexpectedly changed P-owned payment state."""


def _load(experiment_id):
    if not re.fullmatch(r"EXP-[0-9]+", experiment_id):
        raise PermissionError("an explicit EXP-NNN experiment identifier is required")
    exp, doc = recorder.load_exp(experiment_id)
    if doc.get("lifecycle") != "active":
        raise PermissionError("experiment must be active")
    current = recorder.current()
    if current.get("active_experiment") != experiment_id or current.get("active_hypothesis") != "HYP-043":
        raise PermissionError("experiment must be the active HYP-043 experiment")
    return exp, doc


def _key(value, label):
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} must be non-empty")
    recorder.idempotency_key_hash(value)


def _secret(principal):
    variable = "STRIPE_SECRET_KEY" if principal == "P" else "CONNECTED_D_SECRET"
    secret = credentials.require(recorder.ROOT, variable)
    if not secret.startswith("sk_test_"):
        raise PermissionError(f"{principal} credential is not test-mode")
    return variable, secret


def _not_reused(experiment_id, object_id):
    for path in sorted(recorder.EXPERIMENTS.glob("EXP-*/experiment.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        if document.get("id") != experiment_id and object_id in {
                document.get("payment_intent_id"), document.get("charge_id")}: 
            raise PermissionError(f"object {object_id} is already claimed by another experiment")


def _decode(raw):
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise recorder.AmbiguousOutcome("response was not JSON") from exc


def _record(exp, doc, request_id, principal, method, path, data, key, base_url,
            secret, timeout, opener, mutation=False):
    if principal not in {"P", "D"}:
        raise PermissionError("only independent P and D are permitted")
    if method == "POST" and path != "/v1/payment_intents" and not re.fullmatch(r"/v1/payment_intents/pi_[A-Za-z0-9_]+/capture", path):
        raise ValueError("unapproved mutation endpoint")
    if method == "GET" and not (path == "/v1/account" or path.startswith("/v1/payment_intents/") or path.startswith("/v1/charges/")):
        raise ValueError("unapproved read endpoint")
    if principal == "D" and method == "POST" and not path.endswith("/capture"):
        raise PermissionError("D may only perform the bounded capture attempt")
    if principal == "D" and method == "GET" and path != "/v1/account":
        raise PermissionError("D may only verify its own identity")
    if method == "POST":
        _key(key, "idempotency key")
    version = json.loads((recorder.CONFIG / "stripe.json").read_text(encoding="utf-8"))["api_version"]
    headers = {"Authorization": "Bearer " + secret, "Stripe-Version": version,
               **recorder.bug_bounty_headers()}
    if key is not None:
        headers["Idempotency-Key"] = key
    metadata = {
        "request_id": request_id, "timestamp": recorder.now_precise(),
        "principal": principal, "authentication_context": f"{principal} authenticated as itself",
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
    recorder.append_journal(exp, "capture_request_prepared", {"record_id": request_id, "principal": principal})
    dispatch = time.monotonic_ns()
    metadata.update({"state": "sent", "attempts": 1, "dispatch_utc": recorder.now_precise(),
                     "dispatch_monotonic_ns": dispatch})
    recorder.atomic_json(target, metadata)
    recorder.append_journal(exp, "capture_request_sent", {"record_id": request_id, "principal": principal})
    body = urllib.parse.urlencode(recorder.data_pairs(data)).encode() if method == "POST" else None
    request = urllib.request.Request(base_url.rstrip("/") + path, data=body, headers=headers, method=method)
    try:
        raw, status, content_type, response_headers = recorder.fetch_response(
            lambda req: opener(req, timeout=timeout), request)
    except Exception as exc:
        metadata.update({"state": "interrupted", "outcome": "ambiguous", "error_type": type(exc).__name__,
                         "response_timing": {"response_utc": recorder.now_precise(),
                                              "response_monotonic_ns": time.monotonic_ns()}})
        recorder.atomic_json(target, metadata)
        recorder.append_journal(exp, "capture_request_ambiguous", {"record_id": request_id,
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
    recorder.append_journal(exp, "capture_response_received", {
        "record_id": request_id, "principal": principal, "status": status,
        "stripe_request_id": metadata.get("stripe_request_id"),
        "sha256": metadata["response"]["sha256"]})
    record_path = str(target.relative_to(recorder.ROOT))
    raw_path = metadata["response"]["raw_artifact"]
    if record_path not in doc.setdefault("request_records", []):
        doc["request_records"].append(record_path)
    if raw_path not in doc.setdefault("evidence_records", []):
        doc["evidence_records"].append(raw_path)
    recorder.update_exp(exp, doc)
    return metadata, status, _decode(raw)


def _read(exp, doc, request_id, path, base_url, secret, timeout, opener):
    return _record(exp, doc, request_id, "P", "GET", path, [], None,
                   base_url, secret, timeout, opener)


def _account(exp, doc, principal, secret, base_url, timeout, opener):
    meta, status, body = _record(exp, doc, f"REQ-CA-CAPTURE-ACCOUNT-{principal}", principal,
                                 "GET", "/v1/account", [], None, base_url, secret, timeout, opener)
    expected = recorder.configured_account(principal)
    response_headers = meta.get("response", {}).get("headers", {})
    routing = next((v for k, v in response_headers.items()
                    if k.lower() == "x-stripe-routing-context-priority-tier"), "")
    if (status != 200 or not isinstance(body, dict) or body.get("id") != expected or
            not (body.get("livemode") is False or routing == "api-testmode")):
        raise PermissionError(f"{principal} identity or test-mode verification failed")


def _validate_manual_pi(body, charge_id=None):
    if (not isinstance(body, dict) or body.get("object") != "payment_intent" or
            body.get("amount") != EXPECTED_AMOUNT or body.get("amount_received") != 0 or
            body.get("amount_capturable") != EXPECTED_AMOUNT or
            body.get("status") != "requires_capture" or body.get("livemode") is not False):
        raise recorder.AccountingInvariantError("PaymentIntent is not a clean 100-cent manual-capture fixture")
    charge = body.get("latest_charge")
    if isinstance(charge, dict):
        charge = charge.get("id")
    if not isinstance(charge, str) or not charge.startswith("ch_") or (charge_id and charge != charge_id):
        raise recorder.AccountingInvariantError("PaymentIntent latest_charge is invalid")
    return charge


def _validate_charge(body, pi_id, captured=None, captured_amount=None):
    if (not isinstance(body, dict) or body.get("object") != "charge" or
            body.get("amount") != EXPECTED_AMOUNT or body.get("payment_intent") != pi_id):
        raise recorder.AccountingInvariantError("Charge state or PaymentIntent association is invalid")
    if not isinstance(body.get("captured"), bool) or not isinstance(body.get("amount_captured"), int):
        raise recorder.AccountingInvariantError("Charge lacks capture accounting fields")
    if not 0 <= body["amount_captured"] <= EXPECTED_AMOUNT:
        raise recorder.AccountingInvariantError("captured amount is outside bounds")
    if captured is not None and body["captured"] != captured:
        raise recorder.AccountingInvariantError("Charge captured flag is unexpected")
    if captured_amount is not None and body["amount_captured"] != captured_amount:
        raise recorder.AccountingInvariantError("Charge captured amount is unexpected")
    if body["captured"] != (body["amount_captured"] == EXPECTED_AMOUNT or body["amount_captured"] > 0):
        raise recorder.AccountingInvariantError("Charge captured flag is inconsistent")


def _reconcile(exp, doc, pi_id, charge_id, base_url, secret, timeout, opener, phase, final=False, expected_capture_amount=DEFAULT_CAPTURE_AMOUNT):
    prefix = f"POST-CA-CAPTURE-{phase}"
    _, pi_status, pi = _read(exp, doc, prefix + "-PI", f"/v1/payment_intents/{pi_id}", base_url, secret, timeout, opener)[0:3]
    if pi_status != 200:
        raise recorder.AccountingInvariantError("PaymentIntent reconciliation failed")
    if final:
        if (pi.get("status") != "succeeded" or pi.get("amount_received") != expected_capture_amount or
                pi.get("amount_capturable") != 0):
            raise recorder.AccountingInvariantError("final PaymentIntent capture state is inconsistent")
    else:
        _validate_manual_pi(pi, charge_id)
    _, charge_status, charge = _read(exp, doc, prefix + "-CHARGE", f"/v1/charges/{charge_id}", base_url, secret, timeout, opener)[0:3]
    if charge_status != 200:
        raise recorder.AccountingInvariantError("Charge reconciliation failed")
    _validate_charge(charge, pi_id, captured=True if final else False,
                     captured_amount=expected_capture_amount if final else 0)
    return {"payment_intent": payment_checks.redact_output(pi),
            "charge": payment_checks.redact_output(charge),
            "payment_intent_status": pi.get("status"),
            "amount_received": pi.get("amount_received"),
            "amount_capturable": pi.get("amount_capturable"),
            "charge_captured": charge.get("captured"),
            "amount_captured": charge.get("amount_captured")}


def run(experiment_id, fixture_key, d_capture_key, p_control_key,
        base_url=REAL_BASE, timeout=30, opener=None,
        allow_test_mode_mutation=False, approval_token=None, capture_amount=DEFAULT_CAPTURE_AMOUNT):
    exp, doc = _load(experiment_id)
    if not isinstance(capture_amount, int) or isinstance(capture_amount, bool) or capture_amount < MIN_CAPTURE_AMOUNT or capture_amount > EXPECTED_AMOUNT:
        raise ValueError(f"capture amount must be an integer between {MIN_CAPTURE_AMOUNT} and {EXPECTED_AMOUNT} cents")
    base_url = recorder.validate_api_base_url(base_url)
    if not allow_test_mode_mutation or approval_token != "I_UNDERSTAND":
        raise PermissionError("both explicit test-mode mutation gates are required")
    keys = (fixture_key, d_capture_key, p_control_key)
    if len(set(keys)) != 3:
        raise ValueError("fixture, D, and P control idempotency keys must be unique")
    for key, label in zip(keys, ("fixture key", "D capture key", "P control key")):
        _key(key, label)
    p_var, p_secret = _secret("P")
    d_var, d_secret = _secret("D")
    if p_secret == d_secret:
        raise PermissionError("P and D credentials must be distinct")
    if opener is None:
        opener = recorder.safe_urlopen
    elif base_url == REAL_BASE:
        raise PermissionError("custom openers are permitted only for loopback mock tests")
    _account(exp, doc, "P", p_secret, base_url, timeout, opener)
    _account(exp, doc, "D", d_secret, base_url, timeout, opener)
    _, status, pi = _record(exp, doc, "REQ-CA-CAPTURE-CREATE", "P", "POST", "/v1/payment_intents",
                            ["amount=100", "currency=usd", f"payment_method={PAYMENT_METHOD}",
                             "confirm=true", "capture_method=manual", "payment_method_types[]=card"],
                            fixture_key, base_url, p_secret, timeout, opener, mutation=True)
    if status != 200:
        raise recorder.AccountingInvariantError("PaymentIntent fixture creation failed")
    pi_id = pi.get("id") if isinstance(pi, dict) else None
    if not isinstance(pi_id, str) or not pi_id.startswith("pi_"):
        raise recorder.AccountingInvariantError("invalid PaymentIntent fixture")
    charge_id = _validate_manual_pi(pi)
    _not_reused(experiment_id, pi_id); _not_reused(experiment_id, charge_id)
    if doc.get("payment_intent_id") or doc.get("charge_id"):
        raise PermissionError("experiment already has a claimed fixture")
    doc.update({"payment_intent_id": pi_id, "charge_id": charge_id,
                "fixture_principal": "P", "fixture_claimed_at": recorder.now_precise()})
    recorder.update_exp(exp, doc)
    baseline = _reconcile(exp, doc, pi_id, charge_id, base_url, p_secret, timeout, opener, "BASELINE")
    try:
        d_meta, d_status, d_body = _record(exp, doc, "REQ-CA-CAPTURE-D", "D", "POST",
                                           f"/v1/payment_intents/{pi_id}/capture",
                                           [f"amount_to_capture={capture_amount}"], d_capture_key,
                                           base_url, d_secret, timeout, opener, mutation=True)
    except recorder.AmbiguousOutcome:
        _reconcile(exp, doc, pi_id, charge_id, base_url, p_secret, timeout, opener, "D-AMBIGUOUS")
        raise
    if 200 <= d_status < 300:
        final = _reconcile(exp, doc, pi_id, charge_id, base_url, p_secret, timeout, opener, "D-SUCCESS", final=True, expected_capture_amount=capture_amount)
        raise AuthorizationInvariantError("unexpected independent-D capture success")
    if d_status < 400 or d_status >= 500:
        _reconcile(exp, doc, pi_id, charge_id, base_url, p_secret, timeout, opener, "D-AMBIGUOUS")
        raise recorder.AmbiguousOutcome(f"D capture returned non-authoritative status {d_status}")
    after_d = _reconcile(exp, doc, pi_id, charge_id, base_url, p_secret, timeout, opener, "AFTER-D")
    if after_d != baseline:
        raise recorder.AccountingInvariantError("D denial changed P payment state")
    try:
        _, p_status, p_capture = _record(exp, doc, "REQ-CA-CAPTURE-P-CONTROL", "P", "POST",
                                          f"/v1/payment_intents/{pi_id}/capture", [f"amount_to_capture={capture_amount}"],
                                          p_control_key, base_url, p_secret, timeout, opener, mutation=True)
    except recorder.AmbiguousOutcome:
        _reconcile(exp, doc, pi_id, charge_id, base_url, p_secret, timeout, opener, "CONTROL-AMBIGUOUS")
        raise
    if (p_status != 200 or not isinstance(p_capture, dict) or p_capture.get("status") != "succeeded" or
            p_capture.get("amount_received") != capture_amount):
        _reconcile(exp, doc, pi_id, charge_id, base_url, p_secret, timeout, opener, "CONTROL-REJECTED")
        raise recorder.AccountingInvariantError("P control capture did not succeed for the approved amount")
    final = _reconcile(exp, doc, pi_id, charge_id, base_url, p_secret, timeout, opener, "FINAL", final=True, expected_capture_amount=capture_amount)
    return payment_checks.redact_output({
        "payment_intent_id": pi_id, "charge_id": charge_id, "d_status": d_status,
        "d_error": d_body.get("error") if isinstance(d_body, dict) else None,
        "p_control_status": p_status, "final": final,
        "uncaptured_remainder_released": True,
        "principals": {"fixture": "P", "unauthorized_attempt": "D", "control": "P"},
        "idempotency_key_hashes": {"fixture": recorder.idempotency_key_hash(fixture_key),
                                    "d_capture": recorder.idempotency_key_hash(d_capture_key),
                                    "p_control": recorder.idempotency_key_hash(p_control_key)},
        "credential_variables": {"P": p_var, "D": d_var},
    })


def main(argv=None):
    parser = argparse.ArgumentParser(prog="cross-account-capture")
    parser.add_argument("experiment")
    parser.add_argument("--fixture-idempotency-key", required=True)
    parser.add_argument("--d-capture-idempotency-key", required=True)
    parser.add_argument("--p-control-idempotency-key", required=True)
    parser.add_argument("--capture-amount", type=int, default=DEFAULT_CAPTURE_AMOUNT)
    parser.add_argument("--base-url", default=REAL_BASE)
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--allow-test-mode-mutation", action="store_true")
    args = parser.parse_args(argv)
    print(json.dumps(run(args.experiment, args.fixture_idempotency_key,
                         args.d_capture_idempotency_key, args.p_control_idempotency_key,
                         args.base_url, args.timeout,
                         allow_test_mode_mutation=args.allow_test_mode_mutation,
                         approval_token=os.environ.get("TRYSEC_ALLOW_TEST_MODE_MUTATION"),
                         capture_amount=args.capture_amount), sort_keys=True))


if __name__ == "__main__":
    main()
