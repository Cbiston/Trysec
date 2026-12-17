#!/usr/bin/env python3
"""Bounded P-owned sequential cumulative-refund integrity workflow."""
from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request

import credentials
import recorder

EXPECTED_AMOUNT = 100
FIRST_REFUND = 60
SECOND_REFUND = 50
PAYMENT_METHOD = "pm_card_visa"
OUTPUT_SENSITIVE_KEYS = {"client_secret", "authorization", "api_key", "secret_key", "password", "token"}


def redact_output(value):
    """Remove credential-like fields from returned summaries and diagnostics."""
    if isinstance(value, dict):
        return {key: redact_output(item) for key, item in value.items()
                if key.lower() not in OUTPUT_SENSITIVE_KEYS}
    if isinstance(value, list):
        return [redact_output(item) for item in value]
    return value


def _decode(raw):
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise recorder.AmbiguousOutcome("response was not JSON") from exc


def _key(value, label):
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} must be non-empty")
    recorder.idempotency_key_hash(value)


def _load(experiment_id):
    if not re.fullmatch(r"EXP-[0-9]+", experiment_id):
        raise PermissionError("an explicit EXP-NNN experiment identifier is required")
    exp, doc = recorder.load_exp(experiment_id)
    if doc.get("lifecycle") != "active":
        raise PermissionError("experiment must be active")
    active = recorder.current()
    if active.get("active_experiment") != experiment_id or not active.get("active_hypothesis"):
        raise PermissionError("experiment is not the active approved experiment")
    return exp, doc


def _not_reused(experiment_id, object_id):
    for path in sorted(recorder.EXPERIMENTS.glob("EXP-*/experiment.json")):
        try:
            document = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if document.get("id") != experiment_id and object_id in {
            document.get("payment_intent_id"), document.get("charge_id")
        }:
            raise PermissionError(f"object {object_id} is already claimed by another experiment")


def _record(exp, doc, request_id, method, path, data, key, base_url, secret,
            timeout, opener, mutation=False):
    if method == "POST" and path not in {"/v1/payment_intents", "/v1/refunds"}:
        raise ValueError("unapproved mutation endpoint")
    if method == "GET" and not (
        path.startswith("/v1/payment_intents/") or
        path.startswith("/v1/charges/") or path == "/v1/refunds" or
        path.startswith("/v1/refunds?") or path.startswith("/v1/refunds/")
    ):
        raise ValueError("unapproved read endpoint")
    if method == "POST":
        _key(key, "idempotency key")
    version = json.loads((recorder.CONFIG / "stripe.json").read_text(encoding="utf-8"))["api_version"]
    headers = {"Authorization": "Bearer " + secret, "Stripe-Version": version,
               **recorder.bug_bounty_headers()}
    if key is not None:
        headers["Idempotency-Key"] = key
    metadata = {
        "request_id": request_id,
        "timestamp": recorder.now_precise(),
        "principal": "P",
        "authentication_context": "P authenticated as itself",
        "credential_variable": "STRIPE_SECRET_KEY",
        "authorization_present": True,
        "stripe_account_target": None,
        "resolved_stripe_account_header": None,
        "request_headers": {k: v for k, v in headers.items()
                            if k.lower() not in {"authorization", "idempotency-key"}},
        "method": method,
        "path": path,
        "data": recorder.redacted_data(data),
        "idempotency_key_hash": recorder.idempotency_key_hash(key) if key else None,
        "attempts": 0,
        "state": "prepared",
        "response_missing": True,
        "mutation": mutation,
    }
    target = exp / "requests" / (request_id + ".json")
    recorder.atomic_json(target, metadata)
    recorder.append_journal(exp, "payment_refund_request_prepared", {"record_id": request_id})
    dispatch = time.monotonic_ns()
    metadata.update({"state": "sent", "attempts": 1,
                     "dispatch_utc": recorder.now_precise(),
                     "dispatch_monotonic_ns": dispatch})
    recorder.atomic_json(target, metadata)
    recorder.append_journal(exp, "payment_refund_request_sent", {"record_id": request_id})
    body = urllib.parse.urlencode(recorder.data_pairs(data)).encode() if method == "POST" else None
    request = urllib.request.Request(str(base_url).rstrip("/") + path, data=body,
                                     headers=headers, method=method)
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
        recorder.append_journal(exp, "payment_refund_request_ambiguous",
                                {"record_id": request_id, "error_type": type(exc).__name__})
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
        raise recorder.EvidenceCaptureError(
            f"{request_id}: response evidence commit failed"
        ) from exc
    recorder.atomic_json(target, metadata)
    recorder.append_journal(exp, "payment_refund_response_received",
                            {"record_id": request_id, "status": status,
                             "stripe_request_id": metadata.get("stripe_request_id"),
                             "sha256": metadata["response"]["sha256"]})
    record_path = str(target.relative_to(recorder.ROOT))
    raw_path = metadata["response"]["raw_artifact"]
    if record_path not in doc.setdefault("request_records", []):
        doc["request_records"].append(record_path)
    if raw_path not in doc.setdefault("evidence_records", []):
        doc["evidence_records"].append(raw_path)
    recorder.update_exp(exp, doc)
    return metadata, _decode(raw)


def _read(exp, doc, request_id, path, base_url, secret, timeout, opener):
    return _record(exp, doc, request_id, "GET", path, [], None,
                   base_url, secret, timeout, opener)


def _validate_payment_intent(body, expected_charge=None):
    if not isinstance(body, dict) or body.get("object") != "payment_intent":
        raise recorder.AccountingInvariantError("invalid PaymentIntent state")
    if (body.get("amount") != EXPECTED_AMOUNT or
            body.get("amount_received") != EXPECTED_AMOUNT or
            body.get("status") != "succeeded" or body.get("livemode") is not False):
        raise recorder.AccountingInvariantError("PaymentIntent is not a succeeded 100-cent test payment")
    charge = body.get("latest_charge")
    if isinstance(charge, dict):
        charge = charge.get("id")
    if (not isinstance(charge, str) or not charge.startswith("ch_") or
            (expected_charge and charge != expected_charge)):
        raise recorder.AccountingInvariantError("PaymentIntent latest_charge is invalid")
    return charge


def _validate_charge(body, payment_intent, expected_refunded=None):
    if (not isinstance(body, dict) or body.get("object") != "charge" or
            body.get("amount") != EXPECTED_AMOUNT or
            body.get("payment_intent") != payment_intent):
        raise recorder.AccountingInvariantError("Charge state or PaymentIntent association is invalid")
    if not isinstance(body.get("amount_refunded"), int) or not isinstance(body.get("refunded"), bool):
        raise recorder.AccountingInvariantError("Charge lacks refund accounting fields")
    if not 0 <= body["amount_refunded"] <= EXPECTED_AMOUNT:
        raise recorder.AccountingInvariantError("Charge refund amount is outside bounds")
    if expected_refunded is not None and body["amount_refunded"] != expected_refunded:
        raise recorder.AccountingInvariantError("Charge amount_refunded is unexpected")
    if body["refunded"] != (body["amount_refunded"] == EXPECTED_AMOUNT):
        raise recorder.AccountingInvariantError("Charge refunded flag is inconsistent")


def _validate_refunds(body, charge, payment_intent, expected_total=None):
    if not isinstance(body, dict) or not isinstance(body.get("data"), list):
        raise recorder.AccountingInvariantError("invalid refund list")
    seen, total = set(), 0
    for item in body["data"]:
        if (not isinstance(item, dict) or not isinstance(item.get("id"), str) or
                item["id"] in seen):
            raise recorder.AccountingInvariantError("invalid or duplicate refund")
        seen.add(item["id"])
        if (item.get("charge") != charge or item.get("payment_intent") != payment_intent or
                not isinstance(item.get("amount"), int) or item["amount"] <= 0 or
                item.get("status") != "succeeded"):
            raise recorder.AccountingInvariantError("refund status, amount, or parent is invalid")
        total += item["amount"]
    if expected_total is not None and total != expected_total:
        raise recorder.AccountingInvariantError("refund total is inconsistent")
    return total, seen


def _final_reconcile(exp, doc, payment_intent, charge, base_url, secret, timeout, opener, phase):
    prefix = f"POST-REFUND-{phase}"
    _, pi = _read(exp, doc, prefix + "-PI", f"/v1/payment_intents/{payment_intent}", base_url, secret, timeout, opener)
    _validate_payment_intent(pi, charge)
    _, charge_body = _read(exp, doc, prefix + "-CHARGE", f"/v1/charges/{charge}", base_url, secret, timeout, opener)
    _, refunds = _read(exp, doc, prefix + "-LIST", f"/v1/refunds?charge={urllib.parse.quote(charge)}", base_url, secret, timeout, opener)
    total, ids = _validate_refunds(refunds, charge, payment_intent)
    _validate_charge(charge_body, payment_intent, total)
    objects = []
    for index, refund_id in enumerate(sorted(ids), 1):
        _, obj = _read(exp, doc, f"{prefix}-REFUND-{index:02d}", f"/v1/refunds/{refund_id}", base_url, secret, timeout, opener)
        _validate_refunds({"data": [obj]}, charge, payment_intent, obj.get("amount"))
        objects.append(obj)
    if total > EXPECTED_AMOUNT:
        raise recorder.AccountingInvariantError("refunds exceed original amount")
    doc["final_state"] = {"payment_intent_id": payment_intent, "charge_id": charge,
                           "amount_refunded": charge_body["amount_refunded"],
                           "refunded": charge_body["refunded"],
                           "refund_ids": sorted(ids), "refund_total": total}
    recorder.update_exp(exp, doc)
    return {"payment_intent": pi, "charge": charge_body, "refunds": refunds,
            "refund_objects": objects}


def run(experiment_id, fixture_key, first_refund_key, second_refund_key,
        base_url="https://api.stripe.com", timeout=30, opener=None,
        secret=None, allow_test_mode_mutation=False):
    keys = (fixture_key, first_refund_key, second_refund_key)
    if len(set(keys)) != 3:
        raise ValueError("all idempotency keys must be unique")
    for key, label in zip(keys, ("fixture key", "first refund key", "second refund key")):
        _key(key, label)
    exp, doc = _load(experiment_id)
    secret = secret or credentials.require(recorder.ROOT, "STRIPE_SECRET_KEY")
    recorder._test_mode_guard(secret, base_url, allow_test_mode_mutation)
    opener = opener or recorder.safe_urlopen
    _, pi = _record(exp, doc, "REQ-REFUND-CREATE", "POST", "/v1/payment_intents",
                    ["amount=100", "currency=usd", f"payment_method={PAYMENT_METHOD}",
                     "confirm=true", "payment_method_types[]=card"], fixture_key,
                    base_url, secret, timeout, opener, True)
    payment_intent = pi.get("id") if isinstance(pi, dict) else None
    charge = _validate_payment_intent(pi)
    if not isinstance(payment_intent, str) or not payment_intent.startswith("pi_"):
        raise recorder.AccountingInvariantError("invalid PaymentIntent ID")
    if not (200 <= json.loads((exp / "requests" / "REQ-REFUND-CREATE.json").read_text())["response"]["status"] < 300):
        raise recorder.AccountingInvariantError("PaymentIntent creation failed")
    _not_reused(experiment_id, payment_intent); _not_reused(experiment_id, charge)
    if doc.get("payment_intent_id") or doc.get("charge_id"):
        raise PermissionError("experiment already has a claimed fixture")
    doc.update({"payment_intent_id": payment_intent, "charge_id": charge,
                "payment_refund_fixture_claimed_at": recorder.now_precise()})
    recorder.update_exp(exp, doc)
    recorder.append_journal(exp, "payment_refund_fixture_claimed",
                            {"payment_intent_id": payment_intent, "charge_id": charge})
    _, baseline_pi = _read(exp, doc, "POST-REFUND-BASELINE-PI", f"/v1/payment_intents/{payment_intent}", base_url, secret, timeout, opener)
    _validate_payment_intent(baseline_pi, charge)
    _, baseline_charge = _read(exp, doc, "POST-REFUND-BASELINE-CHARGE", f"/v1/charges/{charge}", base_url, secret, timeout, opener)
    _validate_charge(baseline_charge, payment_intent, 0)
    _, baseline_refunds = _read(exp, doc, "POST-REFUND-BASELINE-LIST", f"/v1/refunds?charge={urllib.parse.quote(charge)}", base_url, secret, timeout, opener)
    _validate_refunds(baseline_refunds, charge, payment_intent, 0)
    try:
        _, first = _record(exp, doc, "REQ-REFUND-FIRST", "POST", "/v1/refunds",
                           [f"charge={charge}", "amount=60"], first_refund_key,
                           base_url, secret, timeout, opener, True)
    except recorder.AmbiguousOutcome:
        _final_reconcile(exp, doc, payment_intent, charge, base_url, secret, timeout, opener, "AFTER-FIRST-AMBIGUOUS")
        raise
    if (not isinstance(first, dict) or first.get("object") != "refund" or
            first.get("status") != "succeeded" or first.get("amount") != FIRST_REFUND):
        raise recorder.AccountingInvariantError("first refund was not exactly 60 cents and succeeded")
    _final_reconcile(exp, doc, payment_intent, charge, base_url, secret, timeout, opener, "AFTER-FIRST")
    try:
        second_meta, second = _record(exp, doc, "REQ-REFUND-SECOND", "POST", "/v1/refunds",
                                      [f"charge={charge}", "amount=50"], second_refund_key,
                                      base_url, secret, timeout, opener, True)
    except recorder.AmbiguousOutcome:
        _final_reconcile(exp, doc, payment_intent, charge, base_url, secret, timeout, opener, "AFTER-AMBIGUOUS")
        raise
    final = _final_reconcile(exp, doc, payment_intent, charge, base_url, secret, timeout, opener, "FINAL")
    status = second_meta["response"]["status"]
    if 200 <= status < 300:
        raise recorder.AccountingInvariantError("unexpected second refund success")
    return redact_output({"payment_intent_id": payment_intent, "charge_id": charge,
                          "first_refund": first, "second_status": status,
                          "second_refund": second, "final": final})


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(prog="payment-refund-integrity")
    parser.add_argument("experiment")
    parser.add_argument("--fixture-idempotency-key", required=True)
    parser.add_argument("--first-refund-idempotency-key", required=True)
    parser.add_argument("--second-refund-idempotency-key", required=True)
    parser.add_argument("--base-url", default="https://api.stripe.com")
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--allow-test-mode-mutation", action="store_true")
    args = parser.parse_args(argv)
    print(json.dumps(run(args.experiment, args.fixture_idempotency_key, args.first_refund_idempotency_key, args.second_refund_idempotency_key, args.base_url, args.timeout, allow_test_mode_mutation=args.allow_test_mode_mutation), sort_keys=True))


if __name__ == "__main__":
    main()
