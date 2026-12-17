"""Bounded independent connected-account application-fee authorization workflow for HYP-045."""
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

EXPECTED_AMOUNT = 1000
INITIAL_FEE = 100
CONTROL_FEE = 200
PAYMENT_METHOD = "pm_card_visa"
REAL_BASE = "https://api.stripe.com"
ACCOUNT_ID_RE = re.compile(r"acct_[A-Za-z0-9]+$")


class AuthorizationInvariantError(Exception):
    """An independent principal changed P-owned fee state."""


def _load(experiment_id):
    if not re.fullmatch(r"EXP-[0-9]+", experiment_id):
        raise PermissionError("an explicit EXP-NNN experiment identifier is required")
    exp, doc = recorder.load_exp(experiment_id)
    if doc.get("lifecycle") != "active":
        raise PermissionError("experiment must be active")
    current = recorder.current()
    if current.get("active_experiment") != experiment_id or current.get("active_hypothesis") != "HYP-045":
        raise PermissionError("experiment must be the active HYP-045 experiment")
    return exp, doc


def _secret(principal):
    if principal == "P":
        variable = "STRIPE_SECRET_KEY"
    elif re.fullmatch(r"[A-Z]", principal) and principal != "P":
        variable = f"CONNECTED_{principal}_SECRET"
    else:
        raise PermissionError("recipient principal must be an independent configured account")
    secret = credentials.require(recorder.ROOT, variable)
    if not secret.startswith("sk_test_"):
        raise PermissionError(f"{principal} credential is not test-mode")
    return variable, secret


def _key(value, label):
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} must be non-empty")
    recorder.idempotency_key_hash(value)


def _resolve_destination(principal, explicit_account_id):
    if principal == "P" or not re.fullmatch(r"[A-Z]", principal):
        raise PermissionError("recipient principal must be an independent configured account")
    if not isinstance(explicit_account_id, str) or not ACCOUNT_ID_RE.fullmatch(explicit_account_id):
        raise PermissionError("recipient account ID must be a valid Stripe account ID")
    destination = recorder.configured_account(principal)
    if destination != explicit_account_id:
        raise PermissionError("explicit recipient account ID does not match configured principal")
    if not isinstance(destination, str) or not ACCOUNT_ID_RE.fullmatch(destination):
        raise PermissionError("destination must resolve to a Stripe account ID")
    if destination in {"D", "P", "C", "R", "U"}:
        raise PermissionError("unresolved principal alias cannot be sent as a destination")
    return destination


def _not_reused(experiment_id, object_id):
    for path in sorted(recorder.EXPERIMENTS.glob("EXP-*/experiment.json")):
        document = json.loads(path.read_text(encoding="utf-8"))
        if document.get("id") != experiment_id and object_id in {
                document.get("payment_intent_id"), document.get("charge_id"),
                document.get("transfer_id")}: 
            raise PermissionError(f"object {object_id} is already claimed by another experiment")


def _decode(raw):
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise recorder.AmbiguousOutcome("response was not JSON") from exc


def _allocate_request_id(exp, logical_id):
    """Keep logical step names stable while making every attempt immutable."""
    candidate = logical_id
    attempt = 2
    while ((exp / "requests" / f"{candidate}.json").exists() or
           (exp / "responses" / f"{candidate}.raw").exists()):
        candidate = f"{logical_id}-ATTEMPT-{attempt:03d}"
        attempt += 1
    return candidate


def _record(exp, doc, request_id, principal, method, path, data, key, base_url,
            secret, timeout, opener, mutation=False, recipient_principal="R"):
    logical_id = request_id
    request_id = _allocate_request_id(exp, logical_id)
    if principal not in {"P", recipient_principal}:
        raise PermissionError("request principal is outside this experiment")
    if method == "POST":
        allowed = path == "/v1/payment_intents" or re.fullmatch(
            r"/v1/payment_intents/pi_[A-Za-z0-9_]+", path) or re.fullmatch(
            r"/v1/payment_intents/pi_[A-Za-z0-9_]+/confirm", path)
        if not allowed:
            raise ValueError("unapproved mutation endpoint")
        _key(key, "idempotency key")
    if method == "GET":
        allowed = (path == "/v1/account" or path.startswith("/v1/payment_intents/") or
                   path.startswith("/v1/charges/") or path.startswith("/v1/transfers/") or
                   path.startswith("/v1/application_fees/") or path.startswith("/v1/balance_transactions/") or
                   path.startswith("/v1/accounts/"))
        if not allowed:
            raise ValueError("unapproved read endpoint")
    if principal == recipient_principal and method == "POST" and not re.fullmatch(
            r"/v1/payment_intents/pi_[A-Za-z0-9_]+", path):
        raise PermissionError("D may only perform the bounded fee update")
    if principal == recipient_principal and method == "GET" and path != "/v1/account":
        raise PermissionError("D may only verify its own identity")
    version = json.loads((recorder.CONFIG / "stripe.json").read_text(encoding="utf-8"))["api_version"]
    headers = {"Authorization": "Bearer " + secret, "Stripe-Version": version,
               **recorder.bug_bounty_headers()}
    if key is not None:
        headers["Idempotency-Key"] = key
    metadata = {
        "request_id": request_id, "logical_operation": logical_id, "timestamp": recorder.now_precise(),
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
    recorder.append_journal(exp, "application_fee_request_prepared", {"record_id": request_id, "logical_operation": logical_id, "principal": principal})
    dispatch = time.monotonic_ns()
    metadata.update({"state": "sent", "attempts": 1, "dispatch_utc": recorder.now_precise(),
                     "dispatch_monotonic_ns": dispatch})
    recorder.atomic_json(target, metadata)
    recorder.append_journal(exp, "application_fee_request_sent", {"record_id": request_id, "logical_operation": logical_id, "principal": principal})
    body = urllib.parse.urlencode(recorder.data_pairs(data)).encode() if method == "POST" else None
    request = urllib.request.Request(base_url.rstrip("/") + path, data=body, headers=headers, method=method)
    try:
        raw, status, content_type, response_headers = recorder.fetch_response(
            lambda req: opener(req, timeout=timeout), request)
    except Exception as exc:
        response_mono = time.monotonic_ns()
        metadata.update({"state": "interrupted", "outcome": "ambiguous", "error_type": type(exc).__name__,
                         "transport_diagnostics": recorder.transport_diagnostics(
                             exc, response_mono - dispatch, "opener_invoked"),
                         "response_timing": {"response_utc": recorder.now_precise(),
                                              "response_monotonic_ns": response_mono}})
        recorder.atomic_json(target, metadata)
        recorder.append_journal(exp, "application_fee_request_ambiguous", {"record_id": request_id, "automatic_retry": False})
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
    recorder.append_journal(exp, "application_fee_response_received", {
        "record_id": request_id, "principal": principal, "status": status,
        "stripe_request_id": metadata.get("stripe_request_id"), "sha256": metadata["response"]["sha256"]})
    record_path = str(target.relative_to(recorder.ROOT))
    raw_path = metadata["response"]["raw_artifact"]
    if record_path not in doc.setdefault("request_records", []): doc["request_records"].append(record_path)
    if raw_path not in doc.setdefault("evidence_records", []): doc["evidence_records"].append(raw_path)
    recorder.update_exp(exp, doc)
    return metadata, status, _decode(raw)


def _read(exp, doc, request_id, path, base_url, secret, timeout, opener, recipient_principal="R"):
    return _record(exp, doc, request_id, "P", "GET", path, [], None, base_url, secret, timeout, opener, recipient_principal=recipient_principal)


def _account(exp, doc, principal, secret, base_url, timeout, opener, recipient_principal="R"):
    meta, status, body = _record(exp, doc, f"REQ-CA-FEE-ACCOUNT-{principal}", principal, "GET",
                                 "/v1/account", [], None, base_url, secret, timeout, opener, recipient_principal=recipient_principal)
    expected = recorder.configured_account(principal)
    caps = body.get("capabilities") if isinstance(body, dict) else None
    if (status != 200 or not isinstance(body, dict) or body.get("id") != expected or
            not _test_mode_evidence(meta, body) or
            (principal == "P" and body.get("charges_enabled") is not True) or
            not isinstance(caps, dict) or caps.get("card_payments") != "active" or
            caps.get("transfers") != "active"):
        raise PermissionError(f"{principal} identity, test-mode, or capability verification failed")
    return body


def _test_mode_evidence(metadata, body):
    """Require an unambiguous test-mode signal from body and/or response headers."""
    if not isinstance(body, dict):
        return False
    headers = (metadata or {}).get("response", {}).get("headers", {})
    routing = next((value for key, value in headers.items()
                    if key.lower() == "x-stripe-routing-context-priority-tier"), None)
    json_mode = body.get("livemode", None)
    if json_mode is True:
        return False
    if json_mode is False:
        return routing in (None, "api-testmode")
    return routing == "api-testmode"


def _fee(body, expected, destination):
    if (not isinstance(body, dict) or body.get("object") != "payment_intent" or
            body.get("amount") != EXPECTED_AMOUNT or body.get("currency") != "usd" or
            body.get("application_fee_amount") != expected):
        raise recorder.AccountingInvariantError("PaymentIntent fee or test-mode state is inconsistent")
    td = body.get("transfer_data") or {}
    if td.get("destination") != destination:
        raise recorder.AccountingInvariantError("PaymentIntent destination is inconsistent")


def _pi_read(exp, doc, name, pi_id, base_url, secret, timeout, opener, recipient_principal="R"):
    meta, status, body = _read(exp, doc, name, f"/v1/payment_intents/{pi_id}", base_url, secret, timeout, opener, recipient_principal)
    if status != 200 or not _test_mode_evidence(meta, body):
        raise recorder.AccountingInvariantError("PaymentIntent reconciliation or test-mode validation failed")
    return body


def _final_checks(pi, charge, transfer, fee, balance_transactions, pi_id, charge_id, destination):
    _fee(pi, CONTROL_FEE, destination)
    if pi.get("status") != "succeeded" or pi.get("amount_received") != EXPECTED_AMOUNT:
        raise recorder.AccountingInvariantError("final PaymentIntent state is inconsistent")
    if (charge.get("object") != "charge" or charge.get("amount") != EXPECTED_AMOUNT or
            charge.get("payment_intent") != pi_id or not charge.get("captured") or
            charge.get("application_fee") != fee.get("id")):
        raise recorder.AccountingInvariantError("Charge association or capture state is inconsistent")
    if (transfer.get("object") != "transfer" or transfer.get("amount") != EXPECTED_AMOUNT or
            transfer.get("destination") != destination or
            transfer.get("source_transaction") != charge_id or
            not isinstance(transfer.get("destination_payment"), str)):
        raise recorder.AccountingInvariantError("destination Transfer accounting is inconsistent")
    if (fee.get("object") != "application_fee" or fee.get("amount") != CONTROL_FEE or
            fee.get("account") != destination or
            fee.get("charge") != transfer.get("destination_payment")):
        raise recorder.AccountingInvariantError("ApplicationFee must reference the destination payment")
    for item in balance_transactions:
        if item.get("object") != "balance_transaction" or item.get("livemode") is not False:
            raise recorder.AccountingInvariantError("balance transaction is invalid")


def run(experiment_id, fixture_key, recipient_fee_key, p_control_key, confirm_key,
        recipient_principal, recipient_account_id, base_url=REAL_BASE, timeout=30, opener=None,
        allow_test_mode_mutation=False, approval_token=None):
    exp, doc = _load(experiment_id)
    base_url = recorder.validate_api_base_url(base_url)
    if not allow_test_mode_mutation or approval_token != "I_UNDERSTAND":
        raise PermissionError("both explicit test-mode mutation gates are required")
    if recipient_principal == "P" or not re.fullmatch(r"[A-Z]", recipient_principal):
        raise PermissionError("recipient principal must be an independent configured account")
    keys = (fixture_key, recipient_fee_key, p_control_key, confirm_key)
    if len(set(keys)) != len(keys): raise ValueError("all idempotency keys must be unique")
    for key, label in zip(keys, ("fixture key", "recipient fee key", "P control key", "confirm key")): _key(key, label)
    p_var, p_secret = _secret("P"); recipient_var, recipient_secret = _secret(recipient_principal)
    if p_secret == recipient_secret: raise PermissionError("P and recipient credentials must be distinct")
    if opener is None: opener = recorder.safe_urlopen
    elif base_url == REAL_BASE: raise PermissionError("custom openers are permitted only for loopback mock tests")
    _account(exp, doc, "P", p_secret, base_url, timeout, opener, recipient_principal)
    _account(exp, doc, recipient_principal, recipient_secret, base_url, timeout, opener, recipient_principal)
    destination = _resolve_destination(recipient_principal, recipient_account_id)
    relationship_meta, relationship_status, relationship = _record(
        exp, doc, "REQ-CA-FEE-RELATIONSHIP-D", "P", "GET",
        f"/v1/accounts/{destination}", [], None, base_url, p_secret, timeout, opener, recipient_principal=recipient_principal)
    if (relationship_status != 200 or not isinstance(relationship, dict) or
            relationship.get("id") != destination or not _test_mode_evidence(
                relationship_meta, relationship)):
        raise PermissionError("P-to-D Connect relationship verification failed")
    create_meta, status, pi = _record(exp, doc, "REQ-CA-FEE-CREATE", "P", "POST", "/v1/payment_intents",
                            ["amount=1000", "currency=usd", f"payment_method={PAYMENT_METHOD}",
                             "payment_method_types[]=card",
                             "application_fee_amount=100", f"transfer_data[destination]={destination}", "confirm=false"],
                            fixture_key, base_url, p_secret, timeout, opener, mutation=True, recipient_principal=recipient_principal)
    if status != 200 or not isinstance(pi, dict) or not _test_mode_evidence(create_meta, pi):
        raise recorder.AccountingInvariantError("fixture creation or test-mode validation failed")
    pi_id = pi.get("id")
    if not isinstance(pi_id, str) or not pi_id.startswith("pi_"): raise recorder.AccountingInvariantError("invalid PaymentIntent fixture")
    _fee(pi, INITIAL_FEE, destination)
    if pi.get("status") != "requires_confirmation": raise recorder.AccountingInvariantError("fixture is not awaiting confirmation")
    _not_reused(experiment_id, pi_id)
    if doc.get("payment_intent_id"): raise PermissionError("experiment already has a claimed fixture")
    doc.update({"payment_intent_id": pi_id, "fixture_principal": "P", "fixture_claimed_at": recorder.now_precise()}); recorder.update_exp(exp, doc)
    baseline = payment_checks.redact_output(_pi_read(exp, doc, "REQ-CA-FEE-BASELINE-PI", pi_id, base_url, p_secret, timeout, opener, recipient_principal))
    recipient_path = f"/v1/payment_intents/{pi_id}"
    try:
        _, recipient_status, recipient_body = _record(exp, doc, "REQ-CA-FEE-RECIPIENT", recipient_principal, "POST", recipient_path,
                                       ["application_fee_amount=200"], recipient_fee_key, base_url, recipient_secret, timeout, opener, mutation=True, recipient_principal=recipient_principal)
    except recorder.AmbiguousOutcome:
        _pi_read(exp, doc, "REQ-CA-FEE-RECIPIENT-AMBIGUOUS-PI", pi_id, base_url, p_secret, timeout, opener, recipient_principal); raise
    after_d = payment_checks.redact_output(_pi_read(exp, doc, "REQ-CA-FEE-AFTER-D-PI", pi_id, base_url, p_secret, timeout, opener, recipient_principal))
    if 200 <= recipient_status < 300:
        raise AuthorizationInvariantError("unexpected independent-D application-fee update success")
    if recipient_status < 400 or recipient_status >= 500: raise recorder.AmbiguousOutcome(f"recipient update returned non-authoritative status {recipient_status}")
    if after_d != baseline: raise recorder.AccountingInvariantError("D denial changed P PaymentIntent state")
    _, p_status, p_body = _record(exp, doc, "REQ-CA-FEE-P-CONTROL", "P", "POST", recipient_path,
                                  ["application_fee_amount=200"], p_control_key, base_url, p_secret, timeout, opener, mutation=True, recipient_principal=recipient_principal)
    if p_status != 200 or p_body.get("application_fee_amount") != CONTROL_FEE:
        _pi_read(exp, doc, "REQ-CA-FEE-CONTROL-REJECTED-PI", pi_id, base_url, p_secret, timeout, opener)
        raise recorder.AccountingInvariantError("P application-fee control update failed")
    _, confirm_status, confirmed = _record(exp, doc, "REQ-CA-FEE-CONFIRM", "P", "POST",
                                            f"/v1/payment_intents/{pi_id}/confirm", [f"payment_method={PAYMENT_METHOD}"],
                                            confirm_key, base_url, p_secret, timeout, opener, mutation=True, recipient_principal=recipient_principal)
    if confirm_status != 200: raise recorder.AccountingInvariantError("PaymentIntent confirmation failed")
    final_pi = _pi_read(exp, doc, "REQ-CA-FEE-FINAL-PI", pi_id, base_url, p_secret, timeout, opener)
    charge_id = final_pi.get("latest_charge") if isinstance(final_pi.get("latest_charge"), str) else (final_pi.get("latest_charge") or {}).get("id")
    if not charge_id: raise recorder.AccountingInvariantError("final PaymentIntent lacks latest charge")
    charge_meta, cs, charge = _read(exp, doc, "REQ-CA-FEE-FINAL-CHARGE", f"/v1/charges/{charge_id}", base_url, p_secret, timeout, opener, recipient_principal)[0:3]
    if cs != 200 or not _test_mode_evidence(charge_meta, charge):
        raise recorder.AccountingInvariantError("Charge retrieval or test-mode validation failed")
    transfer_id = charge.get("transfer"); fee_id = charge.get("application_fee")
    if not isinstance(transfer_id, str) or not isinstance(fee_id, str): raise recorder.AccountingInvariantError("final Charge lacks transfer/application fee IDs")
    transfer_meta, ts, transfer = _read(exp, doc, "REQ-CA-FEE-FINAL-TRANSFER", f"/v1/transfers/{transfer_id}", base_url, p_secret, timeout, opener, recipient_principal)[0:3]
    fee_meta, fs, fee = _read(exp, doc, "REQ-CA-FEE-FINAL-FEE", f"/v1/application_fees/{fee_id}", base_url, p_secret, timeout, opener, recipient_principal)[0:3]
    if (ts != 200 or fs != 200 or not _test_mode_evidence(transfer_meta, transfer) or
            not _test_mode_evidence(fee_meta, fee)):
        raise recorder.AccountingInvariantError("final destination objects or test-mode validation failed")
    ids = [("charge", charge.get("balance_transaction")), ("transfer", transfer.get("balance_transaction")), ("fee", fee.get("balance_transaction"))]
    balance_transactions = []
    for label, bt_id in ids:
        if not isinstance(bt_id, str): raise recorder.AccountingInvariantError(f"{label} lacks balance transaction")
        bt_meta, bs, bt = _read(exp, doc, "REQ-CA-FEE-BT-" + label.upper(), f"/v1/balance_transactions/{bt_id}", base_url, p_secret, timeout, opener, recipient_principal)[0:3]
        if bs != 200 or not _test_mode_evidence(bt_meta, bt):
            raise recorder.AccountingInvariantError(f"{label} balance transaction retrieval or test-mode validation failed")
        balance_transactions.append(bt)
    _final_checks(final_pi, charge, transfer, fee, balance_transactions, pi_id, charge_id, destination)
    return payment_checks.redact_output({"payment_intent_id": pi_id, "charge_id": charge_id,
        "recipient_status": recipient_status, "recipient_error": recipient_body.get("error") if isinstance(recipient_body, dict) else None,
        "p_control_status": p_status, "confirm_status": confirm_status, "final": final_pi,
        "transfer": transfer, "application_fee": fee, "balance_transactions": balance_transactions,
        "principals": {"fixture": "P", "unauthorized_attempt": recipient_principal, "control": "P", "confirmation": "P"},
        "idempotency_key_hashes": {"fixture": recorder.idempotency_key_hash(fixture_key), "recipient_fee": recorder.idempotency_key_hash(recipient_fee_key),
                                    "p_control": recorder.idempotency_key_hash(p_control_key), "confirm": recorder.idempotency_key_hash(confirm_key)},
        "credential_variables": {"P": p_var, recipient_principal: recipient_var}})


def main(argv=None):
    parser = argparse.ArgumentParser(prog="cross-account-application-fee")
    parser.add_argument("experiment")
    parser.add_argument("--fixture-idempotency-key", required=True)
    parser.add_argument("--recipient-principal", required=True)
    parser.add_argument("--recipient-account-id", required=True)
    parser.add_argument("--recipient-fee-idempotency-key", required=True)
    parser.add_argument("--p-control-idempotency-key", required=True)
    parser.add_argument("--confirm-idempotency-key", required=True)
    parser.add_argument("--base-url", default=REAL_BASE)
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--allow-test-mode-mutation", action="store_true")
    args = parser.parse_args(argv)
    print(json.dumps(run(args.experiment, args.fixture_idempotency_key, args.recipient_fee_idempotency_key,
                         args.p_control_idempotency_key, args.confirm_idempotency_key,
                         args.recipient_principal, args.recipient_account_id, args.base_url,
                         args.timeout, allow_test_mode_mutation=args.allow_test_mode_mutation,
                         approval_token=os.environ.get("TRYSEC_ALLOW_TEST_MODE_MUTATION")), sort_keys=True))


if __name__ == "__main__": main()
