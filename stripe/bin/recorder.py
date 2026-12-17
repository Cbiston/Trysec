#!/usr/bin/env python3
"""Durable, local-only experiment recorder used by bin/research."""
from __future__ import annotations
import argparse, hashlib, importlib.util, json, os, re, shutil, socket, sys, threading, time, urllib.error, urllib.parse, urllib.request
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import credentials

ROOT=Path(__file__).resolve().parent.parent; STATE=ROOT/"state"; EXPERIMENTS=ROOT/"experiments"; CONFIG=ROOT/"config"; ASSOCIATION_WAL=STATE/"association-wal"
SENSITIVE={"client_secret":"CLIENT_SECRET","api_key":"API_KEY","secret_key":"SECRET_KEY","authorization":"AUTHORIZATION","token":"CREDENTIAL","password":"CREDENTIAL"}
SPECIAL_PRINCIPAL_DESCRIPTIONS={
    "P":"Platform P authenticated as itself.",
    "P_AS_D":"Platform P acting on behalf of D using Stripe-Account; not independent D authentication.",
}
METHODS={"GET","POST","DELETE"}
CONCURRENCY_PRINCIPAL="P"
CONCURRENCY_EXPECTED_AMOUNT=100
CONCURRENCY_REVERSAL_AMOUNT=60
LOOPBACK_HOSTS={"127.0.0.1","localhost","::1"}

def _principal_document():
    try:
        document=json.loads((CONFIG/"principals.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("cannot load config/principals.json") from exc
    definitions=document.get("principals") if isinstance(document,dict) else None
    if not isinstance(definitions,dict) or not definitions:
        raise ValueError("config/principals.json has no valid principals")
    for name, definition in definitions.items():
        if not isinstance(name,str) or not re.fullmatch(r"[A-Z][A-Z0-9_]*",name):
            raise ValueError("malformed principal name")
        if name == "P_AS_D" or not isinstance(definition,dict):
            raise ValueError(f"malformed principal definition: {name}")
        if not isinstance(definition.get("account"),str) or not definition["account"]:
            raise ValueError(f"malformed principal definition: {name}")
        if not isinstance(definition.get("role"),str) or not definition["role"]:
            raise ValueError(f"malformed principal definition: {name}")
    if "P" not in definitions:
        raise ValueError("config/principals.json is missing principal P")
    return definitions

def principal_descriptions():
    # Non-Stripe program workspaces can create metadata-only experiments without
    # defining Stripe account principals. Their request adapters are separately
    # gated in research.py.
    if not (CONFIG / "principals.json").is_file():
        return {}
    definitions=_principal_document()
    descriptions=dict(SPECIAL_PRINCIPAL_DESCRIPTIONS)
    legacy={
        "C":"Independent C authentication.",
        "D":"Independent D authentication.",
        "U":"Independent unrelated account/control authentication.",
    }
    for name, definition in definitions.items():
        if name == "P":
            continue
        descriptions[name]=legacy.get(name, f"Independent {definition['role']}.")
    return descriptions

PRINCIPALS=principal_descriptions()

def configured_account(principal):
    if principal == "P_AS_D":
        principal = "D"
    definitions=_principal_document()
    if principal not in definitions:
        raise ValueError(f"unsupported principal: {principal}")
    override = os.environ.get(f"STRIPE_{principal}_ACCOUNT_ID")
    if override:
        return override
    return definitions[principal]["account"]

def credential_variable(principal):
    definitions=_principal_document()
    if principal == "P":
        return "STRIPE_SECRET_KEY"
    if principal == "P_AS_D":
        if "D" not in definitions:
            raise ValueError("config/principals.json is missing principal D")
        return "STRIPE_SECRET_KEY"
    if principal not in definitions:
        raise ValueError(f"unsupported principal: {principal}")
    return f"CONNECTED_{principal}_SECRET"

def resolve_stripe_account_target(target):
    try:
        definitions=_principal_document()
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    if target not in definitions:
        raise SystemExit(f"invalid Stripe-Account target: {target}")
    if target == "U":
        account = os.environ.get("STRIPE_U_ACCOUNT_ID")
        if not account:
            raise SystemExit("required runtime variable STRIPE_U_ACCOUNT_ID is unavailable")
        return account
    try:
        return configured_account(target)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

def stripe_account_context(principal, explicit_target=None):
    if explicit_target is not None:
        # Explicit target wins in the legacy recorder, but it remains a header
        # target and never changes P_AS_D into independent D authentication.
        return explicit_target, resolve_stripe_account_target(explicit_target)
    if principal == "P_AS_D":
        return None, configured_account("P_AS_D")
    return None, None

def now(): return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00","Z")
def now_precise(): return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00","Z")
def bug_bounty_headers():
    try:
        handle=json.loads((CONFIG/"stripe.json").read_text(encoding="utf-8"))["bug_bounty_handle"]
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError) as exc:
        raise ValueError("configured bug-bounty handle is unavailable") from exc
    if not isinstance(handle,str) or not re.fullmatch(r"[A-Za-z0-9_.-]+",handle):
        raise ValueError("configured bug-bounty handle is invalid")
    return {"X-Bug-Bounty":handle}
def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()
def atomic_json(path,obj):
    tmp=path.with_name(path.name+f".tmp-{os.getpid()}")
    with tmp.open("w",encoding="utf-8") as f:
        json.dump(obj,f,indent=2); f.write("\n"); f.flush(); os.fsync(f.fileno())
    os.replace(tmp,path)
_journal_lock=threading.RLock()
def append_journal(exp,event,metadata):
    rec={"timestamp":now(),"event":event,"experiment_id":exp.name,**metadata}
    p=exp/"journal.jsonl"
    with _journal_lock, p.open("a",encoding="utf-8") as f:
        try:
            import fcntl
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
        except ImportError:
            pass
        try:
            f.write(json.dumps(rec,separators=(",",":"))+"\n"); f.flush(); os.fsync(f.fileno())
        finally:
            try:
                import fcntl
                fcntl.flock(f.fileno(), fcntl.LOCK_UN)
            except ImportError:
                pass
def data_pairs(items):
    pairs=[]
    for item in items or []:
        if "=" not in item:
            raise SystemExit(f"--data requires key=value: {item.split('=',1)[0]}")
        key,value=item.split("=",1)
        pairs.append((key,value))
    return pairs

# Kept as the existing internal name for compatibility; this now performs no
# redaction and returns an ordered duplicate-preserving parameter list.
def redacted_data(items):
    return data_pairs(items)

def encoded_data(items):
    pairs=data_pairs(items)
    return pairs, urllib.parse.urlencode(pairs).encode()
def next_id(prefix,subdir):
    nums=[]
    for p in EXPERIMENTS.glob("EXP-*"):
        for q in (p/subdir).glob(f"{prefix}-*.json") if (p/subdir).exists() else []:
            m=re.fullmatch(prefix+r"-(\d+)\.json",q.name)
            if m: nums.append(int(m.group(1)))
    return f"{prefix}-{max(nums,default=0)+1:03d}"
def next_experiment():
    nums=[int(m.group(1)) for p in EXPERIMENTS.glob("EXP-*") if (m:=re.fullmatch(r"EXP-(\d+)",p.name))]
    hist=json.loads((STATE/"experiments.json").read_text())["experiments"]
    nums += [int(m.group(1)) for x in hist if (m:=re.fullmatch(r"(?:REC-EXP-|EXP-)(\d+)",x["id"]))]
    return f"EXP-{max([len(hist)]+nums,default=0)+1:03d}"
def current(): return json.loads((STATE/"current.json").read_text())
def set_current(exp=None,hyp=None):
    c=current(); c["active_experiment"]=exp; c["active_hypothesis"]=hyp; atomic_json(STATE/"current.json",c)

def atomic_text(path,text):
    tmp=path.with_name(path.name+f".tmp-{os.getpid()}")
    tmp.write_text(text,encoding="utf-8")
    os.replace(tmp,path)

def update_hypothesis_association(hypothesis_id, experiment_id):
    path=STATE/"hypotheses.json"; document=json.loads(path.read_text(encoding="utf-8"))
    hypothesis=next((x for x in document["hypotheses"] if x.get("id")==hypothesis_id),None)
    if hypothesis is None: raise SystemExit(f"unknown hypothesis: {hypothesis_id}")
    ids=hypothesis.setdefault("experiment_ids",[])
    changed=experiment_id not in ids
    if changed:
        ids.append(experiment_id); atomic_json(path,document)
    markdown=STATE/"hypotheses.md"; text=markdown.read_text(encoding="utf-8")
    block=re.compile(rf"(^### {re.escape(hypothesis_id)} — .*?$.*?)(?=^### |^## |\Z)",re.MULTILINE|re.DOTALL)
    def replace(match):
        return re.sub(r"^- Experiments: .*?$", "- Experiments: "+", ".join(ids), match.group(1), count=1, flags=re.MULTILINE)
    updated, count=block.subn(replace,text,count=1)
    if count != 1: raise SystemExit(f"hypothesis markdown entry not found: {hypothesis_id}")
    if updated != text: atomic_text(markdown,updated)

def recover_association_transactions():
    if not ASSOCIATION_WAL.exists(): return
    for marker in sorted(ASSOCIATION_WAL.glob("EXP-*.json")):
        tx=json.loads(marker.read_text(encoding="utf-8")); eid=tx["experiment_id"]; exp=EXPERIMENTS/eid
        for name in ("requests","responses","post-state","derived"): (exp/name).mkdir(parents=True,exist_ok=True)
        if not (exp/"experiment.json").is_file(): atomic_json(exp/"experiment.json",tx["experiment"])
        if not (exp/"journal.jsonl").is_file():
            (exp/"journal.jsonl").write_text("",encoding="utf-8")
            append_journal(exp,"experiment_started",{"record_id":eid,"hypothesis_id":tx["hypothesis_id"]})
        if not (exp/"notes.md").is_file(): (exp/"notes.md").write_text("# Notes\n",encoding="utf-8")
        update_hypothesis_association(tx["hypothesis_id"],eid); set_current(eid,tx["hypothesis_id"]); marker.unlink()

def load_exp(eid):
    p=EXPERIMENTS/eid
    if not (p/"experiment.json").is_file(): raise SystemExit(f"unknown experiment: {eid}")
    return p,json.loads((p/"experiment.json").read_text())
def update_exp(path,obj): obj["updated_at"]=now(); atomic_json(path/"experiment.json",obj)
def safe_fixture(args):
    if args.fixture:
        p=(ROOT/args.fixture).resolve()
        if ROOT not in p.parents and p!=ROOT: raise SystemExit("fixture must be inside the repository")
        body=p.read_bytes(); status=args.fixture_status if args.fixture_status is not None else 200
        return body,status,"application/json" if p.suffix==".json" else "text/plain"
    return None,None,None
def sanitize(raw,filename):
    try:
        spec=importlib.util.spec_from_file_location("local_sanitizer",ROOT/"tools/sanitize_evidence.py"); mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        text=raw.decode("utf-8")
        if filename.endswith(".json"):
            from collections import Counter; c=Counter(); out=mod.sanitize_json(json.loads(text),c); return (json.dumps(out,indent=2)+"\n").encode(),sum(c.values()),sorted(c)
        from collections import Counter
        c=Counter(); out=mod.sanitize_text(text,c); return out.encode(),sum(c.values()),sorted(c)
    except Exception: return None,0,[]
def response_headers(headers):
    return {key:value for key,value in headers.items()}
def _sanitize_transport_text(value):
    text=str(value)
    text=re.sub(r"(?i)bearer\s+[^\s]+", "Bearer [REDACTED]", text)
    text=re.sub(r"(?i)sk_(?:test|live)_[A-Za-z0-9]+", "[REDACTED_KEY]", text)
    text=re.sub(r"(?i)(?:api_key|client_secret|token|password|authorization)=([^&\s]+)", r"\1=[REDACTED]", text)
    def safe_url(match):
        parts=urllib.parse.urlsplit(match.group(0))
        host=parts.hostname or ""
        if parts.port is not None:
            host += ":" + str(parts.port)
        return urllib.parse.urlunsplit((parts.scheme, host, parts.path, "", ""))
    text=re.sub(r"https?://[^\s?]+(?:\?[^\s]*)?", safe_url, text)
    return text[:300]


def transport_diagnostics(exc, elapsed_ns=None, phase_observed="opener_invoked"):
    chain=[]; current=exc; seen=set()
    while current is not None and id(current) not in seen and len(chain) < 8:
        seen.add(id(current)); chain.append(type(current).__name__)
        current=current.__cause__ or current.__context__
    reason=getattr(exc, "reason", None)
    reason_type=type(reason).__name__ if reason is not None else None
    reason_message=_sanitize_transport_text(reason) if reason is not None else None
    candidates=[exc, reason]
    errno_value=next((getattr(item, "errno", None) for item in candidates if getattr(item, "errno", None) is not None), None)
    timeout_types=(TimeoutError, socket.timeout)
    timeout_classified=isinstance(exc, timeout_types) or isinstance(reason, timeout_types) or "timed out" in (reason_message or "").lower()
    return {
        "exception_type": type(exc).__name__,
        "exception_chain": chain,
        "reason_type": reason_type,
        "reason_message": reason_message,
        "errno": errno_value,
        "timeout_classified": bool(timeout_classified),
        "elapsed_ms": round(elapsed_ns / 1_000_000, 3) if elapsed_ns is not None else None,
        "phase_observed": phase_observed,
        "phase_inferred": "connection_or_response_wait",
        "request_reached_stripe": "not_determined",
    }


def fetch_response(opener, req):
    try:
        with opener(req) as response:
            return response.read(), response.status, response.headers.get("Content-Type","text/plain").split(";",1)[0], response_headers(response.headers)
    except urllib.error.HTTPError as exc:
        try:
            return exc.read(), exc.code, exc.headers.get("Content-Type","text/plain").split(";",1)[0], response_headers(exc.headers)
        finally:
            exc.close()
def record_response(exp,meta,raw,status,content_type,headers=None,kind="request"):
    reqid=meta["request_id"]; suffix="json" if content_type=="application/json" else "txt"
    folder=exp/("responses" if kind=="request" else "post-state"); folder.mkdir(exist_ok=True)
    rawpath=folder/(reqid+".raw")
    if rawpath.exists():
        raise RuntimeError(f"refusing to overwrite immutable evidence: {rawpath}")
    temp=folder/(reqid+f".raw.tmp-{os.getpid()}-{threading.get_ident()}")
    temp.write_bytes(raw)
    with temp.open("rb") as handle: os.fsync(handle.fileno())
    os.replace(temp,rawpath); rawhash=sha(rawpath)
    sanitization="not_run"
    meta.update({"state":"response_received","response_missing":False,"response":{"status":status,"timestamp":now(),"sha256":rawhash,"raw_artifact":str(rawpath.relative_to(ROOT)),"content_type":content_type,"headers":headers or {},"derived_artifact":None,"sanitization_status":sanitization,"redaction_count":0,"redaction_categories":[]}})
    return meta

class AmbiguousOutcome(Exception):
    """The request may have reached Stripe, but no authoritative response exists."""

class EvidenceCaptureError(Exception):
    """Required request evidence could not be committed."""

class AccountingInvariantError(Exception):
    """Authoritative transfer/reversal state violates the expected invariant."""

def idempotency_key_hash(value):
    if not isinstance(value,str) or not value:
        raise ValueError("idempotency key must be a non-empty string")
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def _header(headers, name):
    wanted=name.lower()
    return next((value for key,value in (headers or {}).items() if key.lower()==wanted), None)

def verify_transfer_post_state(transfer, reversal_list, reversal_objects=None, expected_amount=None, expected_transfer_id=None):
    """Validate an authoritative transfer and reversal snapshot without network access."""
    if not isinstance(transfer,dict) or not isinstance(reversal_list,dict):
        raise AccountingInvariantError("transfer and reversal list must be JSON objects")
    amount=transfer.get("amount"); reversed_amount=transfer.get("amount_reversed")
    reversed_flag=transfer.get("reversed"); data=reversal_list.get("data")
    if not isinstance(amount,int) or not isinstance(reversed_amount,int) or not isinstance(reversed_flag,bool) or not isinstance(data,list):
        raise AccountingInvariantError("transfer snapshot is missing required accounting fields")
    if expected_amount is not None and amount != expected_amount:
        raise AccountingInvariantError("transfer amount changed unexpectedly")
    if expected_transfer_id is not None and transfer.get("id") != expected_transfer_id:
        raise AccountingInvariantError("transfer snapshot is for the wrong transfer")
    ids=[]; amounts={}; total=0
    for item in data:
        if not isinstance(item,dict) or not isinstance(item.get("id"),str) or not isinstance(item.get("amount"),int):
            raise AccountingInvariantError("reversal list contains an invalid object")
        if item["id"] in ids:
            raise AccountingInvariantError("reversal list contains a duplicate object ID")
        ids.append(item["id"]); amounts[item["id"]]=item["amount"]; total += item["amount"]
    if total != reversed_amount:
        raise AccountingInvariantError("reversal list total disagrees with transfer amount_reversed")
    if reversed_amount < 0 or reversed_amount > amount:
        raise AccountingInvariantError("amount_reversed is outside the transfer amount bounds")
    if reversed_flag != (reversed_amount == amount):
        raise AccountingInvariantError("reversed flag disagrees with amount_reversed")
    if reversal_objects is not None:
        if not isinstance(reversal_objects,list) or len(reversal_objects) != len(ids):
            raise AccountingInvariantError("individually retrieved reversal objects disagree with list")
        if any(not isinstance(obj,dict) for obj in reversal_objects):
            raise AccountingInvariantError("individually retrieved reversal object is invalid")
        object_ids=[obj.get("id") for obj in reversal_objects]
        if any(not isinstance(object_id,str) for object_id in object_ids) or len(set(object_ids)) != len(object_ids):
            raise AccountingInvariantError("individually retrieved reversals contain duplicate or invalid IDs")
        if sorted(object_ids) != sorted(ids):
            raise AccountingInvariantError("individually retrieved reversal IDs disagree with list")
        for obj in reversal_objects:
            object_id=obj["id"]
            if obj.get("amount") != amounts[object_id]:
                raise AccountingInvariantError("reversal object amount disagrees with authoritative list")
            if obj.get("transfer") != (expected_transfer_id or transfer.get("id")):
                raise AccountingInvariantError("reversal object has the wrong parent transfer")
    return {"amount":amount,"amount_reversed":reversed_amount,"reversed":reversed_flag,"reversal_ids":ids,"reversal_total":total,"transfer_id":transfer.get("id"),"transfer_account":transfer.get("account")}

def validate_api_base_url(base_url, allow_loopback=True):
    parsed=urllib.parse.urlsplit(str(base_url))
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("API base URL must not contain credentials, query, or fragment")
    if parsed.scheme == "https" and parsed.hostname == "api.stripe.com" and parsed.port is None and parsed.path in {"", "/"}:
        return "https://api.stripe.com"
    if allow_loopback and parsed.scheme in {"http","https"} and parsed.hostname in LOOPBACK_HOSTS and parsed.port is not None and parsed.path in {"", "/"}:
        return str(base_url).rstrip("/")
    raise ValueError("API base URL must be https://api.stripe.com or an explicit loopback mock URL")

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "redirects are disabled", headers, None)

def safe_urlopen(req, timeout):
    return urllib.request.build_opener(_NoRedirect()).open(req, timeout=timeout)

def _test_mode_guard(secret, base_url, allow_test_mode_mutation=False):
    if not allow_test_mode_mutation:
        raise PermissionError("mutation execution requires --allow-test-mode-mutation")
    if not isinstance(secret,str) or not secret.startswith("sk_test_"):
        raise PermissionError("live-mode or missing secret rejected")
    validate_api_base_url(base_url)
    if str(base_url).rstrip("/") == "https://api.stripe.com" and os.environ.get("TRYSEC_ALLOW_TEST_MODE_MUTATION") != "I_UNDERSTAND":
        raise PermissionError("set TRYSEC_ALLOW_TEST_MODE_MUTATION=I_UNDERSTAND for explicit test-mode mutation approval")

def run_concurrent_requests(exp, specs, base_url="https://api.stripe.com", timeout=30, opener=None, secret=None, allow_test_mode_mutation=False):
    """Dispatch exactly two requests once, with independent durable evidence."""
    if len(specs) != 2:
        raise ValueError("exactly two request specifications are required")
    request_ids=[spec.get("request_id") for spec in specs]
    idempotency_keys=[spec.get("idempotency_key") for spec in specs]
    if any(not isinstance(value,str) or not value for value in request_ids) or len(set(request_ids)) != 2:
        raise ValueError("request IDs must be two unique non-empty strings")
    if any(not isinstance(value,str) or not value for value in idempotency_keys) or len(set(idempotency_keys)) != 2:
        raise ValueError("idempotency keys must be two unique non-empty strings")
    if any(spec.get("principal", CONCURRENCY_PRINCIPAL) != CONCURRENCY_PRINCIPAL for spec in specs):
        raise PermissionError("concurrent reversal requests require principal P")
    if any(spec.get("data", []) != ["amount=60"] for spec in specs):
        raise ValueError("concurrent reversal requests require 60-cent amounts")
    if timeout <= 0 or timeout > 120:
        raise ValueError("timeout must be between 1 and 120 seconds")
    _test_mode_guard(secret, base_url, allow_test_mode_mutation)
    opener=opener or safe_urlopen
    barrier=threading.Barrier(2); results=[None,None]; errors=[]

    def worker(index, spec):
        reqid=spec["request_id"]; key=spec.get("idempotency_key")
        if not key:
            errors.append(EvidenceCaptureError(f"{reqid}: missing idempotency key")); return
        metadata={"request_id":reqid,"timestamp":now_precise(),"principal":spec.get("principal","P"),"authentication_context":spec.get("authentication_context","concurrency test"),"credential_variable":spec.get("credential_variable"),"authorization_present":bool(secret),"stripe_account_target":spec.get("stripe_account_target"),"resolved_stripe_account_header":spec.get("resolved_stripe_account_header"),"request_headers":{**{k:v for k,v in spec.get("headers",{}).items() if k.lower() not in {"authorization","idempotency-key","x-bug-bounty"}},**bug_bounty_headers()},"method":spec.get("method","POST"),"path":spec["path"],"data":redacted_data(spec.get("data",[])),"idempotency_key_hash":idempotency_key_hash(key),"attempts":0,"dry_run":False,"state":"prepared","response_missing":True}
        target=exp/"requests"/(reqid+".json"); atomic_json(target,metadata); append_journal(exp,"concurrent_request_prepared",{"record_id":reqid,"index":index,"idempotency_key_hash":metadata["idempotency_key_hash"]})
        try:
            barrier.wait(timeout=timeout)
            dispatch_utc=now_precise(); dispatch_mono=time.monotonic_ns()
            metadata.update({"state":"sent","attempts":1,"dispatch_utc":dispatch_utc,"dispatch_monotonic_ns":dispatch_mono}); atomic_json(target,metadata); append_journal(exp,"concurrent_request_dispatched",{"record_id":reqid,"dispatch_utc":dispatch_utc,"dispatch_monotonic_ns":dispatch_mono,"attempt":1})
            headers={"Idempotency-Key":key,"Content-Type":"application/x-www-form-urlencoded",**spec.get("headers",{}),**bug_bounty_headers()}
            if secret: headers["Authorization"]="Bearer "+secret
            req=urllib.request.Request(str(base_url).rstrip("/")+spec["path"],data=urllib.parse.urlencode(data_pairs(spec.get("data",[]))).encode(),headers=headers,method=spec.get("method","POST"))
            raw,status,ctype,response_headers_meta=fetch_response(lambda request: opener(request, timeout=timeout),req)
            response_utc=now_precise(); response_mono=time.monotonic_ns(); metadata["response_timing"]={"response_utc":response_utc,"response_monotonic_ns":response_mono,"elapsed_ns":response_mono-dispatch_mono}; metadata["stripe_request_id"]=_header(response_headers_meta,"Request-Id")
            try:
                metadata=record_response(exp,metadata,raw,status,ctype,response_headers_meta,"request")
                atomic_json(target,metadata)
                append_journal(exp,"concurrent_response_received",{"record_id":reqid,"status":status,"stripe_request_id":metadata.get("stripe_request_id"),"sha256":metadata["response"]["sha256"]})
            except Exception as evidence_error:
                errors.append(EvidenceCaptureError(f"{reqid}: response evidence commit failed: {type(evidence_error).__name__}"))
                return
            results[index]=metadata
        except Exception as exc:
            if isinstance(exc, (RuntimeError, EvidenceCaptureError)) and "immutable evidence" in str(exc):
                errors.append(EvidenceCaptureError(str(exc))); return
            metadata.update({"state":"interrupted","response_missing":True,"outcome":"ambiguous","error_type":type(exc).__name__,"response_timing":{"response_utc":now_precise(),"response_monotonic_ns":time.monotonic_ns()}}); atomic_json(target,metadata); append_journal(exp,"concurrent_request_ambiguous",{"record_id":reqid,"error_type":type(exc).__name__}); results[index]=metadata
    threads=[threading.Thread(target=worker,args=(i,s),daemon=True) for i,s in enumerate(specs)]
    for thread in threads: thread.start()
    for thread in threads: thread.join(timeout+2)
    if any(thread.is_alive() for thread in threads): raise AmbiguousOutcome("concurrency worker did not terminate")
    if errors: raise EvidenceCaptureError("; ".join(str(error) for error in errors))
    doc=json.loads((exp/"experiment.json").read_text(encoding="utf-8"))
    intervals=[(meta.get("dispatch_monotonic_ns"), meta.get("response_timing",{}).get("response_monotonic_ns")) if meta else (None,None) for meta in results]
    overlap=None
    if all(start is not None and end is not None for start,end in intervals):
        overlap=max(intervals[0][0], intervals[1][0]) <= min(intervals[0][1], intervals[1][1])
    doc["client_timing_intervals"]={"request_a":intervals[0],"request_b":intervals[1],"overlap":overlap,"server_simultaneity_established":False}
    for meta in results:
        if meta:
            path=str((exp/"requests"/(meta["request_id"]+".json")).relative_to(ROOT))
            if path not in doc.setdefault("request_records",[]): doc["request_records"].append(path)
            if meta.get("response",{}).get("raw_artifact") and meta["response"]["raw_artifact"] not in doc.setdefault("evidence_records",[]): doc["evidence_records"].append(meta["response"]["raw_artifact"])
    update_exp(exp,doc); return results

def find_request_record(request_id):
    matches=[]
    for exp in sorted(EXPERIMENTS.glob("EXP-*")):
        for folder in ("requests", "post-state"):
            candidate=exp/folder/(request_id+".json")
            if candidate.is_file(): matches.append(candidate)
    if len(matches)!=1:
        raise SystemExit(f"request record not found or ambiguous: {request_id}")
    path=matches[0]
    return path, json.loads(path.read_text(encoding="utf-8"))

def print_stored_response(record):
    response=record.get("response")
    if not response or not response.get("raw_artifact"):
        raise SystemExit("request has no committed response")
    raw=(ROOT/response["raw_artifact"]).read_bytes()
    print("=== RESPONSE ===")
    print("status:", response.get("status"))
    print("=== RESPONSE HEADERS ===")
    for key,value in response.get("headers",{}).items(): print(f"{key}: {value}")
    print("=== RESPONSE BODY ===")
    sys.stdout.flush(); sys.stdout.buffer.write(raw); sys.stdout.buffer.flush()
    if not raw.endswith(b"\n"): sys.stdout.write("\n")
    print("=== EVIDENCE ===")
    print("raw artifact:", response["raw_artifact"])
    print("sha256:", response["sha256"])

def show_response(request_id):
    _path,record=find_request_record(request_id)
    print_stored_response(record)

def show_request_record(request_id):
    _path,record=find_request_record(request_id)
    print("=== REQUEST RECORD ===")
    print(json.dumps(record, indent=2, ensure_ascii=False))
    if record.get("response"):
        print_stored_response(record)

def request_cmd(args,post_state=False):
    try:
        descriptions=principal_descriptions()
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    if args.principal not in descriptions: raise SystemExit("invalid principal")
    if args.method not in METHODS: raise SystemExit("method must be GET, POST, or DELETE")
    if not args.path.startswith("/v1/"): raise SystemExit("path must be a Stripe API path under /v1/")
    explicit_target=getattr(args, "stripe_account_target", None)
    _recorded_target, resolved_target=stripe_account_context(args.principal, explicit_target)
    exp,doc=load_exp(args.experiment); reqid=next_id("POST" if post_state else "REQ","post-state" if post_state else "requests")
    folder=exp/("post-state" if post_state else "requests"); folder.mkdir(exist_ok=True)
    fixture_idempotency=getattr(args, "idempotency_key", None)
    if fixture_idempotency is not None:
        idempotency_key_hash(fixture_idempotency)
    request_headers={**bug_bounty_headers(), **({"Stripe-Account":resolved_target} if resolved_target else {})}
    metadata={"request_id":reqid,"timestamp":now(),"principal":args.principal,"authentication_context":descriptions[args.principal],"credential_variable":credential_variable(args.principal),"authorization_present":False,"stripe_account_target":explicit_target,"resolved_stripe_account_header":resolved_target,"request_headers":request_headers,"idempotency_key_hash":idempotency_key_hash(fixture_idempotency) if fixture_idempotency is not None else None,"method":args.method,"path":args.path,"data":redacted_data(args.data),"stripe_api_version":json.loads((CONFIG/"stripe.json").read_text())["api_version"],"bug_bounty_handle":json.loads((CONFIG/"stripe.json").read_text())["bug_bounty_handle"],"dry_run":bool(args.dry_run),"state":"prepared","response_missing":True}
    target=folder/(reqid+".json"); atomic_json(target,metadata); append_journal(exp,"request_prepared" if not post_state else "post_state_prepared",{"record_id":reqid,"principal":args.principal,"method":args.method,"path":args.path,"dry_run":bool(args.dry_run)})
    if args.simulate_interruption:
        metadata["state"]="sent"; metadata["response_missing"]=True; atomic_json(target,metadata); append_journal(exp,"request_sent",{"record_id":reqid,"simulated":True}); doc["lifecycle"]="interrupted"; update_exp(exp,doc); print(reqid+" interrupted simulation"); return
    raw,status,ctype=safe_fixture(args)
    if raw is None and args.dry_run:
        print(reqid+" prepared; dry-run did not send")
        print("=== REQUEST "+reqid+" ===")
        print("principal:", args.principal)
        print("method:", args.method)
        print("path:", args.path)
        print("request headers:", json.dumps(metadata.get("request_headers", {}), ensure_ascii=False))
        print("request body:", json.dumps(metadata["data"], ensure_ascii=False))
        return
    if raw is None:
        variable=credential_variable(args.principal)
        try:
            secret=credentials.require(ROOT, variable)
        except credentials.EnvFileError as exc:
            raise SystemExit(str(exc)) from exc
        headers={"Authorization":"Bearer "+secret,"Stripe-Version":metadata["stripe_api_version"],**metadata["request_headers"],**bug_bounty_headers()}
        if fixture_idempotency is not None:
            headers["Idempotency-Key"]=fixture_idempotency
        metadata["authorization_present"]=True
        metadata["request_headers"]={key:value for key,value in headers.items() if key.lower() not in {"authorization","idempotency-key"}}
        atomic_json(target,metadata)
        _pairs,data=encoded_data(args.data) if args.method=="POST" else (redacted_data(args.data),None)
        req=urllib.request.Request("https://api.stripe.com"+args.path,data=data,headers=headers,method=args.method)
        try:
            raw,status,ctype,response_meta=fetch_response(urllib.request.urlopen,req)
        except Exception as exc:
            metadata["state"]="interrupted"; metadata["response_missing"]=True; atomic_json(target,metadata); append_journal(exp,"request_interrupted",{"record_id":reqid,"error_type":type(exc).__name__}); doc["lifecycle"]="interrupted"; update_exp(exp,doc); raise
        append_journal(exp,"request_sent",{"record_id":reqid,"principal":args.principal,"method":args.method,"path":args.path})
    else:
        append_journal(exp,"request_fixture_loaded" if args.dry_run else "request_sent",{"record_id":reqid,"fixture":str(args.fixture),"status":status})
    metadata=record_response(exp,metadata,raw,status,ctype,response_meta if raw is not None and not args.fixture else {},"post_state" if post_state else "request"); atomic_json(target,metadata); append_journal(exp,"response_received" if not post_state else "post_state_recorded",{"record_id":reqid,"status":status,"sha256":metadata["response"]["sha256"],"sanitization_status":metadata["response"]["sanitization_status"]})
    key="post_state_records" if post_state else "request_records"; doc.setdefault(key,[]).append(str(target.relative_to(ROOT))); doc.setdefault("evidence_records",[]).append(metadata["response"]["raw_artifact"]); update_exp(exp,doc); print(reqid+" response="+str(status)+" sanitization="+metadata["response"]["sanitization_status"]); print("=== REQUEST "+reqid+" ==="); print("principal:", args.principal); print("method:", args.method); print("path:", args.path); print("request headers:", json.dumps(metadata.get("request_headers", {}), ensure_ascii=False)); print("request body:", json.dumps(redacted_data(args.data), ensure_ascii=False)); print_stored_response(metadata)


def retrieve_transfer_post_state(exp, transfer_id, base_url="https://api.stripe.com", secret=None, expected_amount=None, timeout=30, opener=None, phase="final", expected_transfer_id=None):
    """Fetch transfer, reversal list, and each reversal exactly once, then validate them."""
    if not isinstance(transfer_id,str) or not transfer_id:
        raise ValueError("transfer_id is required")
    if timeout <= 0 or timeout > 120:
        raise ValueError("timeout must be between 1 and 120 seconds")
    if not isinstance(secret,str) or not secret.startswith("sk_test_"):
        raise PermissionError("live-mode or missing secret rejected")
    validate_api_base_url(base_url)
    opener=opener or safe_urlopen
    headers={"Authorization":"Bearer "+secret,**bug_bounty_headers()}
    snapshots=[]
    def fetch(label, path):
        reqid=next_id("POST","post-state")
        meta={"request_id":reqid,"timestamp":now_precise(),"principal":"P","method":"GET","path":path,"state":"prepared","response_missing":True,"post_state_label":phase+":"+label}
        target=exp/"post-state"/(reqid+".json"); atomic_json(target,meta); append_journal(exp,"post_state_prepared",{"record_id":reqid,"label":label})
        dispatch_mono=time.monotonic_ns(); dispatch_utc=now_precise()
        meta.update({"state":"sent","attempts":1,"dispatch_utc":dispatch_utc,"dispatch_monotonic_ns":dispatch_mono}); atomic_json(target,meta); append_journal(exp,"post_state_dispatched",{"record_id":reqid,"label":label,"dispatch_utc":dispatch_utc,"dispatch_monotonic_ns":dispatch_mono})
        request=urllib.request.Request(str(base_url).rstrip("/")+path,headers=headers,method="GET")
        try:
            raw,status,ctype,response_headers_meta=fetch_response(lambda req: opener(req, timeout=timeout),request)
        except Exception as exc:
            meta.update({"state":"interrupted","outcome":"ambiguous","error_type":type(exc).__name__}); atomic_json(target,meta); append_journal(exp,"post_state_ambiguous",{"record_id":reqid,"label":label,"error_type":type(exc).__name__}); raise AmbiguousOutcome(f"post-state retrieval failed for {label}") from exc
        response_mono=time.monotonic_ns(); meta["response_timing"]={"response_utc":now_precise(),"response_monotonic_ns":response_mono,"elapsed_ns":response_mono-dispatch_mono}; meta["stripe_request_id"]=_header(response_headers_meta,"Request-Id")
        meta=record_response(exp,meta,raw,status,ctype,response_headers_meta,"post_state"); atomic_json(target,meta); append_journal(exp,"post_state_recorded",{"record_id":reqid,"label":label,"status":status,"stripe_request_id":meta.get("stripe_request_id"),"sha256":meta["response"]["sha256"]})
        if status != 200:
            raise AmbiguousOutcome(f"post-state retrieval returned HTTP {status} for {label}")
        try: body=json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError,json.JSONDecodeError) as exc: raise AmbiguousOutcome(f"post-state response for {label} was not JSON") from exc
        snapshots.append((target,meta,body)); return body
    transfer=fetch("transfer",f"/v1/transfers/{transfer_id}")
    reversal_list=fetch("reversal_list",f"/v1/transfers/{transfer_id}/reversals")
    reversal_objects=[fetch("reversal:"+item["id"], f"/v1/transfers/{transfer_id}/reversals/{item['id']}") for item in reversal_list.get("data",[]) if isinstance(item,dict) and isinstance(item.get("id"),str)]
    verified=verify_transfer_post_state(transfer,reversal_list,reversal_objects,expected_amount,expected_transfer_id or transfer_id)
    doc=json.loads((exp/"experiment.json").read_text(encoding="utf-8"))
    for target,meta,_body in snapshots:
        path=str(target.relative_to(ROOT)); rawpath=meta["response"]["raw_artifact"]
        if path not in doc.setdefault("post_state_records",[]): doc["post_state_records"].append(path)
        if rawpath not in doc.setdefault("evidence_records",[]): doc["evidence_records"].append(rawpath)
    update_exp(exp,doc); return verified

def _require_concurrency_context(exp_id, exp, transfer_id, claim=False):
    if not re.fullmatch(r"EXP-[0-9]+", exp_id):
        raise PermissionError("an explicit EXP-NNN experiment identifier is required")
    if exp.get("id") != exp_id or exp.get("lifecycle") != "active":
        raise PermissionError("experiment must be the active approved experiment")
    active=current()
    if active.get("active_experiment") != exp_id or not active.get("active_hypothesis"):
        raise PermissionError("experiment is not human-approved in state/current.json")
    claimed=[]
    for candidate in sorted(EXPERIMENTS.glob("EXP-*/experiment.json")):
        try: document=json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError,json.JSONDecodeError): continue
        if document.get("concurrency_transfer_id") == transfer_id:
            claimed.append(document.get("id"))
    if claimed:
        raise PermissionError("transfer is already claimed by a concurrency experiment")
    if claim:
        exp["concurrency_transfer_id"]=transfer_id
        exp["concurrency_run_claimed_at"]=now_precise()
        exp["concurrency_run_state"]="claimed_before_mutation"
        update_exp(EXPERIMENTS/exp_id,exp)
        append_journal(EXPERIMENTS/exp_id,"concurrency_transfer_claimed",{"transfer_id":transfer_id,"mutation_execution":False})

def concurrent_reversal(args):
    exp, doc = load_exp(args.experiment)
    _require_concurrency_context(args.experiment, doc, args.transfer_id)
    if args.principal != CONCURRENCY_PRINCIPAL:
        raise PermissionError("concurrent reversal experiment requires principal P")
    if args.amount_a != CONCURRENCY_REVERSAL_AMOUNT or args.amount_b != CONCURRENCY_REVERSAL_AMOUNT:
        raise ValueError("approved reversal amounts are exactly 60 and 60 cents")
    if args.expected_amount not in (None, CONCURRENCY_EXPECTED_AMOUNT):
        raise ValueError("approved original transfer amount is exactly 100 cents")
    if args.base_url != "https://api.stripe.com" and not (str(args.base_url).startswith("http://127.0.0.1:") or str(args.base_url).startswith("http://localhost:") or str(args.base_url).startswith("http://[::1]:")):
        validate_api_base_url(args.base_url)
    secret=credentials.require(ROOT, credential_variable(CONCURRENCY_PRINCIPAL))
    # Read-only baseline: transfer and reversal list must both be independently captured and clean.
    baseline=retrieve_transfer_post_state(exp,args.transfer_id,base_url=args.base_url,secret=secret,expected_amount=CONCURRENCY_EXPECTED_AMOUNT,timeout=args.timeout,phase="baseline",expected_transfer_id=args.transfer_id)
    if baseline["amount_reversed"] != 0 or baseline["reversed"] or baseline["reversal_ids"]:
        raise AccountingInvariantError("baseline transfer is not clean for the bounded concurrency run")
    owner=baseline.get("transfer_account")
    if owner is not None and owner != configured_account(CONCURRENCY_PRINCIPAL):
        raise PermissionError("baseline transfer is not owned by platform P")
    _exp_path, doc = load_exp(args.experiment)
    _require_concurrency_context(args.experiment, doc, args.transfer_id, claim=True)
    path=f"/v1/transfers/{args.transfer_id}/reversals"
    specs=[
        {"request_id":args.request_id_a,"principal":"P","path":path,"data":["amount=60"],"idempotency_key":args.idempotency_key_a},
        {"request_id":args.request_id_b,"principal":"P","path":path,"data":["amount=60"],"idempotency_key":args.idempotency_key_b},
    ]
    run_error=None; results=None
    try:
        results=run_concurrent_requests(exp and EXPERIMENTS/args.experiment,specs,base_url=args.base_url,timeout=args.timeout,secret=secret,allow_test_mode_mutation=args.allow_test_mode_mutation)
    except Exception as exc:
        run_error=exc
    finally:
        # Reconcile exactly once after any dispatched/ambiguous request; never replay.
        try:
            final=retrieve_transfer_post_state(EXPERIMENTS/args.experiment,args.transfer_id,base_url=args.base_url,secret=secret,expected_amount=CONCURRENCY_EXPECTED_AMOUNT,timeout=args.timeout,phase="final",expected_transfer_id=args.transfer_id)
            if final["amount_reversed"] > CONCURRENCY_EXPECTED_AMOUNT:
                raise AccountingInvariantError("final amount_reversed exceeds transfer amount")
        except Exception as reconciliation_error:
            if run_error is None: raise
            raise run_error from reconciliation_error
    if run_error is not None: raise run_error
    return results

def start(args):
    recover_association_transactions()
    h=next((x for x in json.loads((STATE/"hypotheses.json").read_text())["hypotheses"] if x["id"]==args.hypothesis),None)
    if not h: raise SystemExit("unknown hypothesis")
    eid=next_experiment(); exp=EXPERIMENTS/eid; t=now()
    doc={"id":eid,"hypothesis_id":args.hypothesis,"title":args.title,"branch":h["branch"],"created_at":t,"updated_at":t,"lifecycle":"active","classification":"observation","conclusion":None,"principals":[],"target_objects":[],"request_records":[],"post_state_records":[],"evidence_records":[]}
    ASSOCIATION_WAL.mkdir(parents=True,exist_ok=True)
    atomic_json(ASSOCIATION_WAL/(eid+".json"),{"experiment_id":eid,"hypothesis_id":args.hypothesis,"experiment":doc})
    exp.mkdir(parents=True); [ (exp/d).mkdir() for d in ("requests","responses","post-state","derived")]
    atomic_json(exp/"experiment.json",doc); (exp/"journal.jsonl").write_text("",encoding="utf-8"); (exp/"notes.md").write_text("# Notes\n",encoding="utf-8"); append_journal(exp,"experiment_started",{"record_id":eid,"hypothesis_id":args.hypothesis})
    update_hypothesis_association(args.hypothesis,eid); set_current(eid,args.hypothesis); (ASSOCIATION_WAL/(eid+".json")).unlink(); print(eid)

def plan(args):
    """Create future experiment records without activating or running them."""
    recover_association_transactions()
    hypotheses = json.loads((STATE / "hypotheses.json").read_text())['hypotheses']
    hypothesis = next((x for x in hypotheses if x["id"] == args.hypothesis), None)
    if not hypothesis:
        raise SystemExit("unknown hypothesis")
    created = []
    for title in args.title:
        eid = next_experiment(); exp = EXPERIMENTS / eid; t = now()
        doc = {"id": eid, "hypothesis_id": args.hypothesis, "title": title,
               "branch": hypothesis["branch"], "created_at": t, "updated_at": t,
               "lifecycle": "planned", "preparation_only": True,
               "classification": "observation", "conclusion": None,
               "principals": [], "target_objects": [], "request_records": [],
               "post_state_records": [], "evidence_records": []}
        exp.mkdir(parents=True)
        for directory in ("requests", "responses", "post-state", "derived"):
            (exp / directory).mkdir()
        atomic_json(exp / "experiment.json", doc)
        (exp / "journal.jsonl").write_text("", encoding="utf-8")
        (exp / "notes.md").write_text("# Planned experiment\n\nThis experiment is queued and has not been activated or run.\n", encoding="utf-8")
        append_journal(exp, "experiment_planned", {"record_id": eid, "hypothesis_id": args.hypothesis})
        update_hypothesis_association(args.hypothesis, eid)
        created.append(eid)
    print("\n".join(created))

def activate(args):
    """Activate one planned experiment while preserving the one-active rule."""
    current_pointer = current()
    active_id = current_pointer.get("active_experiment")
    if active_id and active_id != args.experiment:
        active_path = EXPERIMENTS / active_id / "experiment.json"
        if active_path.is_file():
            active = json.loads(active_path.read_text(encoding="utf-8"))
            if active.get("lifecycle") == "active":
                raise SystemExit(f"active experiment already exists: {active_id}; close or abort it first")
    exp, doc = load_exp(args.experiment)
    if doc.get("lifecycle") != "planned":
        raise SystemExit(f"experiment {args.experiment} is not planned")
    doc["lifecycle"] = "active"
    doc.pop("preparation_only", None)
    update_exp(exp, doc)
    append_journal(exp, "experiment_activated", {"record_id": args.experiment, "hypothesis_id": doc["hypothesis_id"]})
    set_current(args.experiment, doc["hypothesis_id"])
    print(args.experiment)
def next_external_id(exp):
    ids=[]
    for path in (exp/"external-evidence").glob("EXT-*.json") if (exp/"external-evidence").exists() else []:
        match=re.fullmatch(r"EXT-(\d+)\.json",path.name)
        if match: ids.append(int(match.group(1)))
    return f"EXT-{max(ids,default=0)+1:03d}"

def import_external_evidence(args):
    exp,doc=load_exp(args.experiment)
    source=(ROOT/args.source).resolve()
    if ROOT not in source.parents and source != ROOT:
        raise SystemExit("external evidence source must be inside the repository")
    if not source.is_file(): raise SystemExit(f"external evidence source not found: {args.source}")
    if not re.fullmatch(r"[A-Za-z0-9._-]+",args.label): raise SystemExit("label must contain only letters, numbers, dot, underscore, or hyphen")
    digest=sha(source); folder=exp/"external-evidence"; folder.mkdir(exist_ok=True)
    existing=[]
    for manifest in sorted(folder.glob("EXT-*.json")):
        try: existing.append(json.loads(manifest.read_text(encoding="utf-8")))
        except json.JSONDecodeError: continue
    for item in existing:
        if item.get("sha256")==digest and item.get("label")==args.label:
            print(json.dumps({"id":item["id"],"status":"already_imported","sha256":digest}))
            return
    external_id=next_external_id(exp); raw_path=folder/(external_id+".raw"); manifest_path=folder/(external_id+".json")
    temp_raw=folder/(external_id+f".raw.tmp-{os.getpid()}"); shutil.copyfile(source,temp_raw)
    with temp_raw.open("rb") as handle: os.fsync(handle.fileno())
    os.replace(temp_raw,raw_path)
    manifest={"id":external_id,"experiment_id":args.experiment,"label":args.label,"provenance":args.provenance,"source":str(source.relative_to(ROOT)),"captured_at":args.captured_at,"imported_at":now(),"recorder_generated":False,"transmission_by_recorder":False,"transmission_status":"externally_captured","request_id":None,"raw_artifact":str(raw_path.relative_to(ROOT)),"sha256":digest}
    atomic_json(manifest_path,manifest)
    records=doc.setdefault("external_evidence_records",[]); records.append(str(manifest_path.relative_to(ROOT))); update_exp(exp,doc)
    append_journal(exp,"external_evidence_imported",{"record_id":external_id,"provenance":args.provenance,"raw_artifact":manifest["raw_artifact"],"sha256":digest,"recorder_generated":False,"transmission_by_recorder":False})
    print(json.dumps({"id":external_id,"status":"imported","raw_artifact":manifest["raw_artifact"],"manifest":str(manifest_path.relative_to(ROOT)),"sha256":digest}))

def note(args):
    exp,doc=load_exp(args.experiment)
    with (exp/"notes.md").open("a",encoding="utf-8") as f: f.write(f"- {now()}: {args.note}\n")
    append_journal(exp,"note_added",{"record_id":args.experiment}); update_exp(exp,doc)
def finish(args,abort=False):
    exp,doc=load_exp(args.experiment); doc["lifecycle"]="aborted" if abort else "completed"; doc["classification"]="inconclusive" if abort else args.classification; doc["conclusion"]=args.reason if abort else args.conclusion; append_journal(exp,"experiment_aborted" if abort else "experiment_closed",{"record_id":args.experiment,"classification":doc["classification"]}); update_exp(exp,doc); c=current();
    if c.get("active_experiment")==args.experiment: set_current(None,None)
def pause(args):
    exp, doc = load_exp(args.experiment)
    if doc.get("lifecycle") != "active":
        raise SystemExit(f"experiment {args.experiment} is not active")
    doc["lifecycle"] = "paused"
    doc["pause_reason"] = args.reason
    append_journal(exp, "experiment_paused", {"record_id": args.experiment, "reason": args.reason})
    update_exp(exp, doc)
    if current().get("active_experiment") == args.experiment:
        set_current(None, doc.get("hypothesis_id"))
    print(args.experiment)
def recover(experiment_id=None):
    experiments=sorted(EXPERIMENTS.glob("EXP-*"))
    if experiment_id:
        experiments=[EXPERIMENTS/experiment_id]
    for exp in experiments:
        if not (exp/"experiment.json").is_file():
            continue
        document=json.loads((exp/"experiment.json").read_text())
        print(f"{exp.name}: lifecycle={document.get('lifecycle')}")
        for p in exp.glob("requests/REQ-*.json"):
            metadata=json.loads(p.read_text())
            if metadata.get("state") not in {"prepared", "sent", "interrupted"} or not metadata.get("response_missing"):
                continue
            state=metadata.get("state")
            transmission=("yes" if state == "sent" else "unknown; it may already have been transmitted")
            print(f"  {p.stem}: pending/write-ahead metadata present")
            print(f"    may already have been transmitted: {transmission}")
            print("    committed response exists: no")
            print("    recommended human action: do not replay automatically; review and deliberately decide next steps")
            recovery=metadata.get("recovery", {})
            recovery.update({
                "transmission_status": "sent_or_may_have_been_transmitted" if state == "sent" else "uncertain_may_have_been_transmitted",
                "committed_response": False,
                "recommended_action": "human_review_before_any_deliberate_continuation; no_automatic_replay",
            })
            metadata["recovery"]=recovery
            atomic_json(p, metadata)
            append_journal(exp, "recovery_reviewed", {"record_id":p.stem, "transmission_status":recovery["transmission_status"], "committed_response":False, "automatic_replay":False})
def _run_cross_account_cli(args):
    from cross_account_idempotency import run
    print(json.dumps(run(args.experiment, args.fixture_idempotency_key, args.idempotency_key_p, args.idempotency_key_r, args.base_url, args.timeout, allow_test_mode_mutation=args.allow_test_mode_mutation), sort_keys=True))

def main(argv):
    p=argparse.ArgumentParser(prog="research"); sp=p.add_subparsers(dest="cmd",required=True)
    principal_choices=sorted(principal_descriptions())
    stripe_account_choices=sorted(_principal_document()) if (CONFIG / "principals.json").is_file() else []
    s=sp.add_parser("experiment"); ss=s.add_subparsers(dest="sub",required=True); a=ss.add_parser("start"); a.add_argument("hypothesis"); a.add_argument("--title",required=True); a.set_defaults(fn=start); a=ss.add_parser("current"); a.set_defaults(fn=lambda x: print(json.dumps(load_exp(current()["active_experiment"])[1],indent=2)) if current().get("active_experiment") else print("no active experiment")); a=ss.add_parser("note"); a.add_argument("experiment"); a.add_argument("note"); a.set_defaults(fn=note); a=ss.add_parser("close"); a.add_argument("experiment"); a.add_argument("--classification",required=True); a.add_argument("--conclusion",required=True); a.set_defaults(fn=lambda x:finish(x)); a=ss.add_parser("abort"); a.add_argument("experiment"); a.add_argument("--reason",required=True); a.set_defaults(fn=lambda x:finish(x,True))
    a=ss.add_parser("plan"); a.add_argument("hypothesis"); a.add_argument("--title",action="append",required=True); a.set_defaults(fn=plan)
    a=ss.add_parser("activate"); a.add_argument("experiment"); a.set_defaults(fn=activate)
    a=ss.add_parser("pause"); a.add_argument("experiment"); a.add_argument("--reason",required=True); a.set_defaults(fn=pause)
    ev=ss.add_parser("evidence"); evs=ev.add_subparsers(dest="evidence_sub",required=True); imp=evs.add_parser("import"); imp.add_argument("experiment"); imp.add_argument("--source",required=True); imp.add_argument("--label",required=True); imp.add_argument("--provenance",default="external_capture",choices=["external_capture"]); imp.add_argument("--captured-at"); imp.set_defaults(fn=import_external_evidence)
    for cmd,post in (("request",False),("post-state",True)):
        a=sp.add_parser(cmd); a.add_argument("experiment"); a.add_argument("--principal",required=True,choices=principal_choices); a.add_argument("--stripe-account-target",choices=stripe_account_choices); a.add_argument("--name",required=True); a.add_argument("--method",required=True); a.add_argument("--path",required=True); a.add_argument("--data",action="append",default=[]); a.add_argument("--dry-run",action="store_true"); a.add_argument("--fixture"); a.add_argument("--fixture-status",type=int); a.add_argument("--simulate-interruption",action="store_true"); a.add_argument("--idempotency-key"); a.set_defaults(fn=lambda x,p=post:request_cmd(x,p))
    a=sp.add_parser("concurrent-reversal"); a.add_argument("experiment"); a.add_argument("--principal",default="P",choices=principal_choices); a.add_argument("--transfer-id",required=True); a.add_argument("--amount-a",required=True,type=int); a.add_argument("--amount-b",required=True,type=int); a.add_argument("--request-id-a",required=True); a.add_argument("--request-id-b",required=True); a.add_argument("--idempotency-key-a",required=True); a.add_argument("--idempotency-key-b",required=True); a.add_argument("--base-url",default="https://api.stripe.com"); a.add_argument("--timeout",type=float,default=30); a.add_argument("--allow-test-mode-mutation",action="store_true"); a.add_argument("--expected-amount",type=int,default=100); a.set_defaults(fn=concurrent_reversal)
    a=sp.add_parser("cross-account-idempotency"); a.add_argument("experiment"); a.add_argument("--fixture-idempotency-key",required=True); a.add_argument("--idempotency-key-p",required=True); a.add_argument("--idempotency-key-r",required=True); a.add_argument("--base-url",default="https://api.stripe.com"); a.add_argument("--timeout",type=float,default=30); a.add_argument("--allow-test-mode-mutation",action="store_true"); a.set_defaults(fn=lambda args: _run_cross_account_cli(args))
    a=sp.add_parser("recover"); a.add_argument("--experiment"); a.set_defaults(fn=lambda x:recover(x.experiment))
    for cmd,handler in (("response",show_response),("request-record",show_request_record)):
        a=sp.add_parser(cmd); a.add_argument("request_id"); a.set_defaults(fn=lambda x,h=handler: h(x.request_id))
    args=p.parse_args(argv); args.fn(args)
