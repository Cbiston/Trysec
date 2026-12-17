"""Read-only Stripe Accounts v2 recipient-configuration inspection."""
from __future__ import annotations
import argparse, json, re, time, urllib.parse, urllib.request
import credentials, recorder

V2_API_VERSION = "2026-09-30.endive"
REAL_BASE = "https://api.stripe.com"
ERROR_CODES = {"account_not_yet_compatible_with_v2", "accounts_v2_access_blocked", "v1_account_instead_of_v2_account"}
ACCOUNT_ID_RE = re.compile(r"acct_[A-Za-z0-9]+\Z")

def _validate_account_id(account_id):
    if not isinstance(account_id, str) or not ACCOUNT_ID_RE.fullmatch(account_id):
        raise ValueError("account ID must be a valid acct_ identifier")
    return account_id

def _load(experiment_id):
    if not re.fullmatch(r"EXP-[0-9]+", experiment_id): raise PermissionError("an explicit EXP-NNN experiment identifier is required")
    exp, doc = recorder.load_exp(experiment_id)
    if doc.get("lifecycle") != "active": raise PermissionError("experiment must be active")
    current = recorder.current()
    if current.get("active_experiment") != experiment_id or current.get("active_hypothesis") != "HYP-045": raise PermissionError("experiment must be the active HYP-045 experiment")
    return exp, doc

def _allocate_attempt(exp, logical_id):
    candidate, attempt = logical_id, 2
    while (exp / "requests" / f"{candidate}.json").exists() or (exp / "responses" / f"{candidate}.raw").exists():
        candidate, attempt = f"{logical_id}-ATTEMPT-{attempt:03d}", attempt + 1
    return candidate

def _test_mode(metadata, body):
    headers = (metadata.get("response") or {}).get("headers", {})
    routing = next((v for k, v in headers.items() if k.lower() == "x-stripe-routing-context-priority-tier"), None)
    live = body.get("livemode") if isinstance(body, dict) else None
    if live is True: return False
    if live is False: return routing in (None, "api-testmode")
    return routing == "api-testmode"

def _recipient_capability(configuration):
    recipient = configuration.get("recipient") if isinstance(configuration, dict) else None
    caps = recipient.get("capabilities") if isinstance(recipient, dict) else None
    balance = caps.get("stripe_balance") if isinstance(caps, dict) else None
    return balance.get("stripe_transfers") if isinstance(balance, dict) else None

def _record(exp, doc, logical_id, account_id, secret, base_url, timeout, opener):
    _validate_account_id(account_id)
    request_id = _allocate_attempt(exp, logical_id)
    query = urllib.parse.urlencode([("include[0]", "configuration.recipient"), ("include[1]", "requirements")])
    path = f"/v2/core/accounts/{account_id}?{query}"
    request_url = base_url.rstrip("/") + path
    parsed = urllib.parse.urlsplit(request_url)
    if parsed.path != f"/v2/core/accounts/{account_id}" or parsed.path.count(account_id) != 1:
        raise PermissionError("constructed Accounts v2 URL does not target the explicitly selected account")
    headers = {"Authorization": "Bearer " + secret, "Stripe-Version": V2_API_VERSION, **recorder.bug_bounty_headers()}
    metadata = {"request_id": request_id, "logical_operation": logical_id, "target_account_id": account_id, "timestamp": recorder.now_precise(), "principal": "P", "authentication_context": "P authenticated as itself", "credential_variable": "STRIPE_SECRET_KEY", "authorization_present": True, "stripe_account_target": None, "resolved_stripe_account_header": None, "request_headers": {"Stripe-Version": V2_API_VERSION, **recorder.bug_bounty_headers()}, "method": "GET", "path": path, "api_namespace": "accounts_v2", "account_id": account_id, "api_version": V2_API_VERSION, "data": [], "attempts": 0, "state": "prepared", "response_missing": True, "mutation": False}
    target = exp / "requests" / (request_id + ".json")
    recorder.atomic_json(target, metadata); recorder.append_journal(exp, "accounts_v2_request_prepared", {"record_id": request_id})
    dispatch = time.monotonic_ns(); metadata.update({"state": "sent", "attempts": 1, "dispatch_utc": recorder.now_precise(), "dispatch_monotonic_ns": dispatch})
    recorder.atomic_json(target, metadata); recorder.append_journal(exp, "accounts_v2_request_sent", {"record_id": request_id})
    request = urllib.request.Request(request_url, headers=headers, method="GET")
    try:
        raw, status, ctype, response_headers = recorder.fetch_response(lambda req: opener(req, timeout=timeout), request)
    except Exception as exc:
        response_mono = time.monotonic_ns(); metadata.update({"state":"interrupted", "outcome":"ambiguous", "error_type":type(exc).__name__, "transport_diagnostics":recorder.transport_diagnostics(exc, response_mono-dispatch, "opener_invoked"), "response_timing":{"response_utc":recorder.now_precise(), "response_monotonic_ns":response_mono, "elapsed_ns":response_mono-dispatch}}); recorder.atomic_json(target, metadata); recorder.append_journal(exp, "accounts_v2_request_ambiguous", {"record_id":request_id, "automatic_retry":False}); raise recorder.AmbiguousOutcome(f"{request_id} has an ambiguous outcome") from exc
    response_mono = time.monotonic_ns(); metadata["response_timing"]={"response_utc":recorder.now_precise(), "response_monotonic_ns":response_mono, "elapsed_ns":response_mono-dispatch}; metadata["stripe_request_id"]=recorder._header(response_headers, "Request-Id")
    metadata = recorder.record_response(exp, metadata, raw, status, ctype, response_headers, "request"); recorder.atomic_json(target, metadata)
    recorder.append_journal(exp, "accounts_v2_response_received", {"record_id":request_id, "status":status, "stripe_request_id":metadata.get("stripe_request_id"), "sha256":metadata["response"]["sha256"]})
    record_path=str(target.relative_to(recorder.ROOT)); raw_path=metadata["response"]["raw_artifact"]
    if record_path not in doc.setdefault("request_records", []): doc["request_records"].append(record_path)
    if raw_path not in doc.setdefault("evidence_records", []): doc["evidence_records"].append(raw_path)
    recorder.update_exp(exp, doc)
    try: body=json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc: raise recorder.AmbiguousOutcome("Accounts v2 response was not JSON") from exc
    return metadata, status, body

def retrieve(experiment_id, account_id, base_url=REAL_BASE, timeout=30, opener=None, attempt_id="REQ-CA-FEE-ACCOUNTS-V2"):
    _validate_account_id(account_id)
    exp, doc = _load(experiment_id); base_url=recorder.validate_api_base_url(base_url); secret=credentials.require(recorder.ROOT, "STRIPE_SECRET_KEY")
    if not secret.startswith("sk_test_"): raise PermissionError("P credential is not test-mode")
    metadata, status, body=_record(exp, doc, attempt_id, account_id, secret, base_url, timeout, opener or recorder.safe_urlopen)
    if status != 200:
        error=body.get("error", {}) if isinstance(body, dict) else {}; code=error.get("code")
        if code in ERROR_CODES: return {"classification":"inconclusive", "status":status, "error_code":code, "error_message":recorder._sanitize_transport_text(error.get("message", "")), "request_id":metadata["request_id"], "stripe_request_id":metadata.get("stripe_request_id"), "sha256":metadata["response"]["sha256"]}
        raise recorder.AmbiguousOutcome(f"Accounts v2 returned HTTP {status}")
    if not isinstance(body, dict) or body.get("id") != account_id: raise PermissionError("Accounts v2 account identity mismatch")
    if not _test_mode(metadata, body): raise PermissionError("Accounts v2 response lacks unambiguous test-mode evidence")
    configuration=body.get("configuration"); recipient=configuration.get("recipient") if isinstance(configuration, dict) else None; capability=_recipient_capability(configuration)
    return {"classification":"verified" if isinstance(recipient, dict) else "inconclusive", "account_id":body["id"], "object":body.get("object"), "applied_configurations":body.get("applied_configurations"), "recipient_configuration_present":isinstance(recipient, dict), "recipient_capability":capability, "recipient_transfer_status":capability.get("status") if isinstance(capability, dict) else None, "recipient_transfer_status_details":capability.get("status_details") if isinstance(capability, dict) else None, "requirements":body.get("requirements"), "request_id":metadata["request_id"], "stripe_request_id":metadata.get("stripe_request_id"), "sha256":metadata["response"]["sha256"], "raw_artifact":metadata["response"]["raw_artifact"]}

def main(argv=None):
    parser=argparse.ArgumentParser(prog="accounts-v2-recipient-read"); parser.add_argument("experiment"); parser.add_argument("--account-id", required=True); parser.add_argument("--attempt-id", default="REQ-CA-FEE-ACCOUNTS-V2"); parser.add_argument("--base-url", default=REAL_BASE); parser.add_argument("--timeout", type=float, default=30); args=parser.parse_args(argv)
    print(json.dumps(retrieve(args.experiment, args.account_id, args.base_url, args.timeout, attempt_id=args.attempt_id), sort_keys=True))

if __name__ == "__main__": main()
