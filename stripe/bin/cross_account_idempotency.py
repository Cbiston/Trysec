"""Bounded P/R transfer-reversal idempotency workflow.

The workflow is explicitly gated and never runs on import. It records every
mutation request once and requires authoritative reconciliation at both ends.
"""
from __future__ import annotations
import json, re, time, urllib.parse, urllib.request
from pathlib import Path
import credentials
import recorder

TRANSFER_AMOUNT = 100
REVERSAL_AMOUNT = 60
PRINCIPALS = {"P", "R"}

class AuthorizationInvariantError(Exception):
    pass


def _secret(principal):
    return credentials.require(recorder.ROOT, recorder.credential_variable(principal))


def _record_request(exp, request_id, principal, path, data, key, base_url, timeout, opener):
    if principal not in PRINCIPALS:
        raise PermissionError("only independent P and R principals are allowed")
    if not re.fullmatch(r"/v1/transfers/tr_[A-Za-z0-9]+/reversals", path):
        raise ValueError("exact transfer-reversal endpoint required")
    if data != ["amount=60"]:
        raise ValueError("exactly 60 cents required")
    if (exp / "requests" / (request_id + ".json")).exists():
        raise recorder.EvidenceCaptureError("request record already exists")
    key_hash = recorder.idempotency_key_hash(key)
    secret = _secret(principal)
    headers = {"Idempotency-Key": key, "Content-Type": "application/x-www-form-urlencoded",
               "Authorization": "Bearer " + secret, **recorder.bug_bounty_headers()}
    meta = {"request_id": request_id, "timestamp": recorder.now_precise(), "principal": principal,
            "authentication_context": "independent principal authentication",
            "credential_variable": recorder.credential_variable(principal),
            "authorization_present": True, "stripe_account_target": None,
            "resolved_stripe_account_header": None,
            "request_headers": {k:v for k,v in headers.items()
                                if k.lower() not in {"authorization", "idempotency-key"}},
            "method": "POST", "path": path, "data": recorder.redacted_data(data),
            "idempotency_key_hash": key_hash, "attempts": 1, "dry_run": False,
            "state": "prepared", "response_missing": True}
    target=exp/"requests"/(request_id+".json")
    recorder.atomic_json(target, meta)
    recorder.append_journal(exp, "cross_account_request_prepared", {
        "record_id": request_id, "principal": principal, "idempotency_key_hash": key_hash})
    dispatch_mono=time.monotonic_ns(); dispatch_utc=recorder.now_precise()
    meta.update({"state":"sent", "dispatch_utc":dispatch_utc,
                 "dispatch_monotonic_ns":dispatch_mono})
    recorder.atomic_json(target, meta)
    recorder.append_journal(exp, "cross_account_request_dispatched", {
        "record_id":request_id, "principal":principal, "dispatch_utc":dispatch_utc,
        "dispatch_monotonic_ns":dispatch_mono, "attempt":1})
    req=urllib.request.Request(str(base_url).rstrip("/")+path,
        data=urllib.parse.urlencode(recorder.data_pairs(data)).encode(), headers=headers, method="POST")
    try:
        raw,status,ctype,rheaders=recorder.fetch_response(
            lambda request: opener(request, timeout=timeout), req)
    except Exception as exc:
        meta.update({"state":"interrupted", "outcome":"ambiguous", "response_missing":True,
                     "error_type":type(exc).__name__, "response_timing":{
                         "response_utc":recorder.now_precise(),
                         "response_monotonic_ns":time.monotonic_ns()}})
        recorder.atomic_json(target, meta)
        recorder.append_journal(exp, "cross_account_request_ambiguous", {
            "record_id":request_id, "principal":principal, "error_type":type(exc).__name__,
            "automatic_retry":False})
        raise recorder.AmbiguousOutcome(request_id+" outcome is ambiguous") from exc
    response_mono=time.monotonic_ns()
    meta["response_timing"]={"response_utc":recorder.now_precise(),
        "response_monotonic_ns":response_mono, "elapsed_ns":response_mono-dispatch_mono}
    meta["stripe_request_id"]=recorder._header(rheaders,"Request-Id")
    try:
        meta=recorder.record_response(exp,meta,raw,status,ctype,rheaders,"request")
        recorder.atomic_json(target,meta)
    except Exception as exc:
        raise recorder.EvidenceCaptureError(request_id+" evidence commit failed") from exc
    recorder.append_journal(exp,"cross_account_response_received",{
        "record_id":request_id,"principal":principal,"status":status,
        "stripe_request_id":meta.get("stripe_request_id"),"sha256":meta["response"]["sha256"]})
    try: body=json.loads(raw.decode())
    except (UnicodeDecodeError,json.JSONDecodeError) as exc:
        raise recorder.EvidenceCaptureError(request_id+" response was not JSON") from exc
    return meta, body


def _create_fixture(exp, base_url, timeout, opener, key):
    secret=_secret("P"); destination=recorder.configured_account("R")
    key_hash=recorder.idempotency_key_hash(key); request_id=recorder.next_id("REQ","requests")
    data=["amount=100","currency=usd","destination="+destination]
    headers={"Idempotency-Key":key,"Content-Type":"application/x-www-form-urlencoded",
             "Authorization":"Bearer "+secret,**recorder.bug_bounty_headers()}
    meta={"request_id":request_id,"timestamp":recorder.now_precise(),"principal":"P",
          "authentication_context":"platform P authenticated as itself",
          "credential_variable":"STRIPE_SECRET_KEY","authorization_present":True,
          "stripe_account_target":None,"resolved_stripe_account_header":None,
          "request_headers":{k:v for k,v in headers.items() if k.lower() not in {"authorization","idempotency-key"}},
          "method":"POST","path":"/v1/transfers","data":recorder.redacted_data(data),
          "idempotency_key_hash":key_hash,"attempts":1,"dry_run":False,"state":"prepared",
          "response_missing":True}
    target=exp/"requests"/(request_id+".json"); recorder.atomic_json(target,meta)
    recorder.append_journal(exp,"cross_account_fixture_prepared",{"record_id":request_id,"idempotency_key_hash":key_hash})
    dispatch_mono=time.monotonic_ns(); meta.update({"state":"sent","dispatch_utc":recorder.now_precise(),"dispatch_monotonic_ns":dispatch_mono})
    recorder.atomic_json(target,meta)
    req=urllib.request.Request(str(base_url).rstrip("/")+"/v1/transfers",
        data=urllib.parse.urlencode(recorder.data_pairs(data)).encode(),headers=headers,method="POST")
    try:
        raw,status,ctype,rheaders=recorder.fetch_response(lambda request: opener(request,timeout=timeout),req)
    except Exception as exc:
        meta.update({"state":"interrupted","outcome":"ambiguous","response_missing":True,"error_type":type(exc).__name__})
        recorder.atomic_json(target,meta); recorder.append_journal(exp,"cross_account_fixture_ambiguous",{"record_id":request_id,"automatic_retry":False})
        raise recorder.AmbiguousOutcome("fixture outcome is ambiguous") from exc
    meta["response_timing"]={"response_utc":recorder.now_precise(),"response_monotonic_ns":time.monotonic_ns()}
    meta["stripe_request_id"]=recorder._header(rheaders,"Request-Id")
    try: meta=recorder.record_response(exp,meta,raw,status,ctype,rheaders,"request"); recorder.atomic_json(target,meta)
    except Exception as exc: raise recorder.EvidenceCaptureError("fixture evidence commit failed") from exc
    try: body=json.loads(raw.decode())
    except (UnicodeDecodeError,json.JSONDecodeError) as exc: raise recorder.EvidenceCaptureError("fixture response was not JSON") from exc
    transfer_id=body.get("id")
    if status != 200 or body.get("object")!="transfer" or not isinstance(transfer_id,str) or not transfer_id.startswith("tr_") or body.get("amount")!=100 or body.get("currency")!="usd" or body.get("destination")!=destination or body.get("livemode") is not False:
        raise recorder.AccountingInvariantError("fixture is not the approved fresh P-owned transfer")
    return transfer_id


def run(exp_id, fixture_key, key_p, key_r, base_url="https://api.stripe.com", timeout=30, opener=None, allow_test_mode_mutation=False):
    exp,doc=recorder.load_exp(exp_id)
    if not re.fullmatch(r"EXP-[0-9]+",exp_id) or doc.get("id")!=exp_id or doc.get("lifecycle")!="active":
        raise PermissionError("explicit active experiment required")
    active=recorder.current()
    if active.get("active_experiment")!=exp_id or not active.get("active_hypothesis"):
        raise PermissionError("human-approved active experiment required")
    if len({fixture_key,key_p,key_r}) != 3:
        raise ValueError("fixture, P, and R idempotency keys must be distinct")
    if timeout <= 0 or timeout > 120: raise ValueError("timeout must be between 1 and 120 seconds")
    base_url=recorder.validate_api_base_url(base_url); opener=opener or recorder.safe_urlopen
    p_secret=_secret("P"); r_secret=_secret("R")
    recorder._test_mode_guard(p_secret,base_url,allow_test_mode_mutation)
    if not r_secret.startswith("sk_test_"): raise PermissionError("R must use a test-mode secret")
    if doc.get("cross_account_transfer_id"): raise PermissionError("transfer already assigned to an experiment")
    transfer_id=_create_fixture(exp,base_url,timeout,opener,fixture_key)
    recorder._require_concurrency_context(exp_id,doc,transfer_id,claim=True)
    baseline=recorder.retrieve_transfer_post_state(exp,transfer_id,base_url=base_url,secret=p_secret,expected_amount=100,timeout=timeout,opener=opener,phase="baseline",expected_transfer_id=transfer_id)
    if baseline["amount_reversed"] != 0 or baseline["reversed"] or baseline["reversal_ids"]: raise recorder.AccountingInvariantError("baseline is not clean")
    if baseline.get("transfer_account") not in (None,recorder.configured_account("P")): raise PermissionError("transfer is not owned by P")
    path=f"/v1/transfers/{transfer_id}/reversals"
    run_error = None; final = None
    p_first = p_replay = r_same = r_fresh = None
    p_body = p_replay_body = r_same_body = r_fresh_body = {}
    try:
        p_first,p_body=_record_request(exp,recorder.next_id("REQ","requests"),"P",path,["amount=60"],key_p,base_url,timeout,opener)
        if p_first["response"]["status"] != 200: raise AuthorizationInvariantError("P reversal was not authorized")
        p_replay,p_replay_body=_record_request(exp,recorder.next_id("REQ","requests"),"P",path,["amount=60"],key_p,base_url,timeout,opener)
        if p_replay["response"]["status"] != 200 or p_body.get("id") != p_replay_body.get("id") or p_body.get("transfer") != transfer_id:
            raise recorder.AccountingInvariantError("P replay was not an identical idempotent result")
        r_same,r_same_body=_record_request(exp,recorder.next_id("REQ","requests"),"R",path,["amount=60"],key_p,base_url,timeout,opener)
        if r_same["response"]["status"] < 400: raise AuthorizationInvariantError("R same-key request unexpectedly authorized")
        if r_same_body.get("id") == p_body.get("id") or r_same_body.get("transfer") == transfer_id:
            raise AuthorizationInvariantError("R same-key request disclosed P reversal")
        r_fresh,r_fresh_body=_record_request(exp,recorder.next_id("REQ","requests"),"R",path,["amount=60"],key_r,base_url,timeout,opener)
        if r_fresh["response"]["status"] < 400: raise AuthorizationInvariantError("R fresh-key control unexpectedly authorized")
        if r_fresh_body.get("id") == p_body.get("id") or r_fresh_body.get("transfer") == transfer_id:
            raise AuthorizationInvariantError("R fresh-key control disclosed P reversal")
    except Exception as exc:
        run_error = exc
    finally:
        try:
            final=recorder.retrieve_transfer_post_state(exp,transfer_id,base_url=base_url,secret=p_secret,expected_amount=100,timeout=timeout,opener=opener,phase="final",expected_transfer_id=transfer_id)
            if final["amount_reversed"] > 100: raise recorder.AccountingInvariantError("final accounting exceeds transfer amount")
        except Exception as reconciliation_error:
            if run_error is None: run_error = reconciliation_error
        doc=json.loads((exp/"experiment.json").read_text())
        for record_path in sorted((exp/"requests").glob("REQ-*.json")):
            rel=str(record_path.relative_to(recorder.ROOT))
            if rel not in doc.setdefault("request_records", []): doc["request_records"].append(rel)
            record=json.loads(record_path.read_text())
            raw=record.get("response", {}).get("raw_artifact")
            if raw and raw not in doc.setdefault("evidence_records", []): doc["evidence_records"].append(raw)
        state="stopped" if run_error is not None else "completed"
        doc.update({"cross_account_transfer_id":transfer_id,"cross_account_run_state":state,"cross_account_request_count":len(list((exp/"requests").glob("REQ-*.json")))})
        recorder.update_exp(exp,doc)
    if run_error is not None: raise run_error
    if final is None: raise recorder.AccountingInvariantError("final reconciliation was not captured")
    if final["amount_reversed"] != 60 or final["reversed"] or final["reversal_ids"] != [p_body.get("id")]: raise recorder.AccountingInvariantError("final accounting is inconsistent")
    return {"transfer_id":transfer_id,"p_reversal_id":p_body.get("id"),"p_first_status":p_first["response"]["status"],"p_replay_status":p_replay["response"]["status"],"r_same_key_status":r_same["response"]["status"],"r_fresh_key_status":r_fresh["response"]["status"],"final":final}

