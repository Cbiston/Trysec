"""Bounded independent connected-account ApplicationFee refund authorization workflow."""
from __future__ import annotations
import argparse, json, os, re, time, urllib.parse, urllib.request
import credentials, recorder

AMOUNT=1000; FEE_AMOUNT=100; REFUND_AMOUNT=50; PAYMENT_METHOD="pm_card_visa"; REAL_BASE="https://api.stripe.com"
ACCOUNT_ID_RE=re.compile(r"acct_[A-Za-z0-9]+$")
class AuthorizationInvariantError(Exception): pass

def _load(eid):
    if not re.fullmatch(r"EXP-[0-9]+",eid): raise PermissionError("explicit experiment ID required")
    exp,doc=recorder.load_exp(eid)
    if doc.get("lifecycle")!="active": raise PermissionError("experiment must be active")
    c=recorder.current()
    if c.get("active_experiment")!=eid or c.get("active_hypothesis")!="HYP-046": raise PermissionError("experiment must be active HYP-046")
    return exp,doc

def _secret(principal):
    var="STRIPE_SECRET_KEY" if principal=="P" else f"CONNECTED_{principal}_SECRET"
    if principal=="P" or not re.fullmatch(r"[A-Z]",principal):
        if principal!="P": raise PermissionError("recipient must be an independent configured principal")
    secret=credentials.require(recorder.ROOT,var)
    if not secret.startswith("sk_test_"): raise PermissionError("live-mode credential rejected")
    return var,secret

def _key(k,label):
    if not isinstance(k,str) or not k: raise ValueError(f"{label} required")
    recorder.idempotency_key_hash(k)

def _destination(principal,account_id):
    if principal=="P" or not re.fullmatch(r"[A-Z]",principal) or not isinstance(account_id,str) or not ACCOUNT_ID_RE.fullmatch(account_id):
        raise PermissionError("explicit independent recipient and valid account ID required")
    if recorder.configured_account(principal)!=account_id: raise PermissionError("recipient ID does not match configured principal")
    return account_id

def _alloc(exp,logical):
    n=logical; i=2
    while (exp/"requests"/(n+".json")).exists() or (exp/"responses"/(n+".raw")).exists(): n=f"{logical}-ATTEMPT-{i:03d}"; i+=1
    return n

def _body(raw):
    try:return json.loads(raw.decode())
    except Exception as e: raise recorder.AmbiguousOutcome("non-JSON response") from e

def _record(exp,doc,logical,principal,method,path,data,key,base,secret,timeout,opener,recipient,mutation=False):
    if principal not in {"P",recipient}: raise PermissionError("principal outside experiment")
    if method=="POST":
        allowed=(path=="/v1/payment_intents" or re.fullmatch(r"/v1/payment_intents/pi_[A-Za-z0-9_]+/confirm",path) or re.fullmatch(r"/v1/application_fees/fee_[A-Za-z0-9_]+/refunds",path))
        if not allowed: raise PermissionError("unapproved mutation endpoint")
        _key(key,"idempotency key")
        if principal==recipient and not re.fullmatch(r"/v1/application_fees/fee_[A-Za-z0-9_]+/refunds",path): raise PermissionError("recipient may only attempt fee refund")
    elif method=="GET":
        allowed=(path=="/v1/account" or path.startswith("/v1/accounts/") or path.startswith("/v1/payment_intents/") or path.startswith("/v1/charges/") or path.startswith("/v1/application_fees/") or path.startswith("/v1/application_fee_refunds/") or path.startswith("/v1/refunds") or path.startswith("/v1/transfers/") or path.startswith("/v1/balance_transactions/"))
        if not allowed: raise PermissionError("unapproved read endpoint")
        if principal==recipient and path!="/v1/account": raise PermissionError("recipient may only verify own account")
    else: raise ValueError("unsupported method")
    version=json.loads((recorder.CONFIG/"stripe.json").read_text())["api_version"]
    headers={"Authorization":"Bearer "+secret,"Stripe-Version":version,**recorder.bug_bounty_headers()}
    if key is not None: headers["Idempotency-Key"]=key
    rid=_alloc(exp,logical); meta={"request_id":rid,"logical_operation":logical,"principal":principal,"authentication_context":f"{principal} authenticated as itself","credential_variable":"STRIPE_SECRET_KEY" if principal=="P" else f"CONNECTED_{principal}_SECRET","authorization_present":True,"stripe_account_target":None,"resolved_stripe_account_header":None,"request_headers":{k:v for k,v in headers.items() if k.lower() not in {"authorization","idempotency-key"}},"method":method,"path":path,"data":recorder.redacted_data(data),"idempotency_key_hash":recorder.idempotency_key_hash(key) if key else None,"attempts":0,"state":"prepared","response_missing":True,"mutation":mutation}
    target=exp/"requests"/(rid+".json"); recorder.atomic_json(target,meta); recorder.append_journal(exp,"fee_refund_request_prepared",{"record_id":rid,"principal":principal,"logical_operation":logical})
    dispatch=time.monotonic_ns(); meta.update({"state":"sent","attempts":1,"dispatch_utc":recorder.now_precise(),"dispatch_monotonic_ns":dispatch}); recorder.atomic_json(target,meta); recorder.append_journal(exp,"fee_refund_request_sent",{"record_id":rid,"principal":principal})
    encoded=urllib.parse.urlencode(recorder.data_pairs(data)).encode() if method=="POST" else None
    req=urllib.request.Request(base.rstrip("/")+path,data=encoded,headers=headers,method=method)
    try: raw,status,ctype,rh=recorder.fetch_response(lambda q:opener(q,timeout=timeout),req)
    except Exception as exc:
        m=time.monotonic_ns(); meta.update({"state":"interrupted","outcome":"ambiguous","error_type":type(exc).__name__,"transport_diagnostics":recorder.transport_diagnostics(exc,m-dispatch,"opener_invoked"),"response_timing":{"response_utc":recorder.now_precise(),"response_monotonic_ns":m,"elapsed_ns":m-dispatch}}); recorder.atomic_json(target,meta); recorder.append_journal(exp,"fee_refund_request_ambiguous",{"record_id":rid,"automatic_retry":False}); raise recorder.AmbiguousOutcome(f"{rid} ambiguous") from exc
    m=time.monotonic_ns(); meta["response_timing"]={"response_utc":recorder.now_precise(),"response_monotonic_ns":m,"elapsed_ns":m-dispatch}; meta["stripe_request_id"]=recorder._header(rh,"Request-Id")
    meta=recorder.record_response(exp,meta,raw,status,ctype,rh,"request"); recorder.atomic_json(target,meta); recorder.append_journal(exp,"fee_refund_response_received",{"record_id":rid,"principal":principal,"status":status,"stripe_request_id":meta.get("stripe_request_id"),"sha256":meta["response"]["sha256"]})
    rp=str(target.relative_to(recorder.ROOT)); rawp=meta["response"]["raw_artifact"]
    if rp not in doc.setdefault("request_records",[]): doc["request_records"].append(rp)
    if rawp not in doc.setdefault("evidence_records",[]): doc["evidence_records"].append(rawp)
    recorder.update_exp(exp,doc); return meta,status,_body(raw)

def _read(exp,doc,logical,path,base,secret,timeout,opener,recipient): return _record(exp,doc,logical,"P","GET",path,[],None,base,secret,timeout,opener,recipient)
def _test(meta,body):
    h=(meta.get("response") or {}).get("headers",{}); route=next((v for k,v in h.items() if k.lower()=="x-stripe-routing-context-priority-tier"),None); live=body.get("livemode") if isinstance(body,dict) else None
    if live is True:return False
    if live is False:return route in (None,"api-testmode")
    return route=="api-testmode"
def _account(exp,doc,principal,secret,base,timeout,opener,recipient):
    m,s,b=_record(exp,doc,"REQ-FEE-REFUND-ACCOUNT-"+principal,principal,"GET","/v1/account",[],None,base,secret,timeout,opener,recipient)
    caps=b.get("capabilities",{}) if isinstance(b,dict) else {}
    if s!=200 or b.get("id")!=recorder.configured_account(principal) or not _test(m,b) or caps.get("card_payments")!="active" or caps.get("transfers")!="active": raise PermissionError(f"{principal} identity/capability verification failed")

def _read_fee(exp,doc,name,fee,base,secret,timeout,opener,recipient):
    m,s,b=_read(exp,doc,name,f"/v1/application_fees/{fee}",base,secret,timeout,opener,recipient)
    if s!=200 or not _test(m,b): raise recorder.AccountingInvariantError("ApplicationFee read failed")
    return b

def _read_fee_refunds(exp,doc,name,fee,base,secret,timeout,opener,recipient):
    m,s,b=_read(exp,doc,name,f"/v1/application_fees/{fee}/refunds",base,secret,timeout,opener,recipient)
    if s!=200 or not _test(m,b): raise recorder.AccountingInvariantError("ApplicationFee refund list read failed")
    return b

def _check_fixture(pi,charge,transfer,fee,destination):
    if pi.get("status")!="succeeded" or pi.get("amount_received")!=AMOUNT or pi.get("application_fee_amount")!=FEE_AMOUNT: raise recorder.AccountingInvariantError("fixture PaymentIntent invalid")
    if charge.get("payment_intent")!=pi.get("id") or charge.get("application_fee")!=fee.get("id") or charge.get("transfer")!=transfer.get("id"): raise recorder.AccountingInvariantError("fixture object ownership invalid")
    if transfer.get("source_transaction")!=charge.get("id") or transfer.get("destination")!=destination or transfer.get("destination_payment")!=fee.get("charge"): raise recorder.AccountingInvariantError("destination-charge relationship invalid")
    if fee.get("account")!=destination or fee.get("amount")!=FEE_AMOUNT: raise recorder.AccountingInvariantError("fee ownership invalid")

def run(eid,fixture_key,r_refund_key,p_control_key,confirm_key,recipient_principal,recipient_account_id,base=REAL_BASE,timeout=30,opener=None,allow_test_mode_mutation=False,approval_token=None):
    exp,doc=_load(eid); base=recorder.validate_api_base_url(base)
    if not allow_test_mode_mutation or approval_token!="I_UNDERSTAND": raise PermissionError("both mutation gates required")
    keys=(fixture_key,r_refund_key,p_control_key,confirm_key)
    if len(set(keys))!=4: raise ValueError("all idempotency keys must be unique")
    for k,l in zip(keys,("fixture","R refund","P control","confirm")): _key(k,l)
    pvar,psec=_secret("P"); rvar,rsec=_secret(recipient_principal)
    if psec==rsec: raise PermissionError("P and recipient credentials must differ")
    destination=_destination(recipient_principal,recipient_account_id); opener=opener or recorder.safe_urlopen
    if opener!=recorder.safe_urlopen and base==REAL_BASE: raise PermissionError("mock opener requires loopback")
    _account(exp,doc,"P",psec,base,timeout,opener,recipient_principal); _account(exp,doc,recipient_principal,rsec,base,timeout,opener,recipient_principal)
    m,s,rel=_record(exp,doc,"REQ-FEE-REFUND-RELATIONSHIP","P","GET",f"/v1/accounts/{destination}",[],None,base,psec,timeout,opener,recipient_principal)
    if s!=200 or rel.get("id")!=destination or not _test(m,rel): raise PermissionError("P-to-recipient relationship failed")
    m,s,pi=_record(exp,doc,"REQ-FEE-REFUND-CREATE","P","POST","/v1/payment_intents",["amount=1000","currency=usd",f"payment_method={PAYMENT_METHOD}","payment_method_types[]=card","application_fee_amount=100",f"transfer_data[destination]={destination}","confirm=false"],fixture_key,base,psec,timeout,opener,recipient_principal,True)
    if s!=200 or not _test(m,pi): raise recorder.AccountingInvariantError("fixture create failed")
    pi_id=pi.get("id"); doc.update({"payment_intent_id":pi_id,"fixture_principal":"P","fixture_claimed_at":recorder.now_precise()}); recorder.update_exp(exp,doc)
    _read(exp,doc,"REQ-FEE-REFUND-BASELINE-PI",f"/v1/payment_intents/{pi_id}",base,psec,timeout,opener,recipient_principal)
    _,s,confirmed=_record(exp,doc,"REQ-FEE-REFUND-CONFIRM","P","POST",f"/v1/payment_intents/{pi_id}/confirm",[f"payment_method={PAYMENT_METHOD}"],confirm_key,base,psec,timeout,opener,recipient_principal,True)
    if s!=200: raise recorder.AccountingInvariantError("confirmation failed")
    final_pi=_read(exp,doc,"REQ-FEE-REFUND-POST-CONFIRM-PI",f"/v1/payment_intents/{pi_id}",base,psec,timeout,opener,recipient_principal)[2]
    charge_id=final_pi.get("latest_charge"); charge=_read(exp,doc,"REQ-FEE-REFUND-CHARGE",f"/v1/charges/{charge_id}",base,psec,timeout,opener,recipient_principal)[2]
    transfer_id=charge.get("transfer"); transfer=_read(exp,doc,"REQ-FEE-REFUND-TRANSFER",f"/v1/transfers/{transfer_id}",base,psec,timeout,opener,recipient_principal)[2]
    fee_id=charge.get("application_fee"); fee=_read_fee(exp,doc,"REQ-FEE-REFUND-FEE-BASELINE",fee_id,base,psec,timeout,opener,recipient_principal)
    _check_fixture(final_pi,charge,transfer,fee,destination)
    try:
        _,rs,rb=_record(exp,doc,"REQ-FEE-REFUND-R",recipient_principal,"POST",f"/v1/application_fees/{fee_id}/refunds",["amount=50"],r_refund_key,base,rsec,timeout,opener,recipient_principal,True)
    except recorder.AmbiguousOutcome:
        _read_fee(exp,doc,"REQ-FEE-REFUND-R-AMBIGUOUS-FEE",fee_id,base,psec,timeout,opener,recipient_principal)
        _read_fee_refunds(exp,doc,"REQ-FEE-REFUND-R-AMBIGUOUS-LIST",fee_id,base,psec,timeout,opener,recipient_principal)
        raise
    if 200<=rs<300: raise AuthorizationInvariantError("R unexpectedly created an ApplicationFee refund")
    if rs<400 or rs>=500: raise recorder.AmbiguousOutcome(f"R fee refund returned non-authoritative HTTP {rs}")
    fee_after=_read_fee(exp,doc,"REQ-FEE-REFUND-AFTER-R-FEE",fee_id,base,psec,timeout,opener,recipient_principal)
    if fee_after.get("amount_refunded",0)!=0 or fee_after.get("refunded") is True: raise recorder.AccountingInvariantError("R denial changed fee state")
    _,ps,pb=_record(exp,doc,"REQ-FEE-REFUND-P-CONTROL","P","POST",f"/v1/application_fees/{fee_id}/refunds",["amount=50"],p_control_key,base,psec,timeout,opener,recipient_principal,True)
    if ps!=200: raise recorder.AccountingInvariantError("P fee refund control failed")
    fee_final=_read_fee(exp,doc,"REQ-FEE-REFUND-FINAL-FEE",fee_id,base,psec,timeout,opener,recipient_principal); refunds=_read_fee_refunds(exp,doc,"REQ-FEE-REFUND-FINAL-LIST",fee_id,base,psec,timeout,opener,recipient_principal)
    items=refunds.get("data",[]); effective=[x for x in items if isinstance(x,dict) and x.get("status") in (None,"succeeded")]
    if fee_final.get("amount_refunded")!=REFUND_AMOUNT or fee_final.get("refunded") is True or len(effective)!=1 or effective[0].get("amount")!=REFUND_AMOUNT or effective[0].get("fee")!=fee_id: raise recorder.AccountingInvariantError("fee refund accounting inconsistent")
    rid=effective[0].get("id"); refund_obj=_read(exp,doc,"REQ-FEE-REFUND-FINAL-REFUND",f"/v1/application_fees/{fee_id}/refunds/{rid}",base,psec,timeout,opener,recipient_principal)[2]
    if refund_obj.get("fee")!=fee_id or refund_obj.get("amount")!=REFUND_AMOUNT: raise recorder.AccountingInvariantError("fee refund parent or amount inconsistent")
    bt_id=refund_obj.get("balance_transaction")
    if not isinstance(bt_id,str): raise recorder.AccountingInvariantError("fee refund lacks balance transaction")
    bt=_read(exp,doc,"REQ-FEE-REFUND-BALANCE-TRANSACTION",f"/v1/balance_transactions/{bt_id}",base,psec,timeout,opener,recipient_principal)[2]
    if bt.get("object")!="balance_transaction" or bt.get("source") not in (rid, None): raise recorder.AccountingInvariantError("fee refund balance transaction inconsistent")
    charge_refunds=_read(exp,doc,"REQ-FEE-REFUND-CHARGE-REFUNDS",f"/v1/refunds?charge={urllib.parse.quote(charge_id)}",base,psec,timeout,opener,recipient_principal)[2]
    reversals=_read(exp,doc,"REQ-FEE-REFUND-TRANSFER-REVERSALS",f"/v1/transfers/{transfer_id}/reversals",base,psec,timeout,opener,recipient_principal)[2]
    if charge_refunds.get("data") or reversals.get("data"): raise recorder.AccountingInvariantError("unexpected charge refund or transfer reversal")
    _read(exp,doc,"REQ-FEE-REFUND-FINAL-PI",f"/v1/payment_intents/{pi_id}",base,psec,timeout,opener,recipient_principal)
    return {"payment_intent_id":pi_id,"charge_id":charge_id,"transfer_id":transfer_id,"application_fee_id":fee_id,"fee_refund_id":rid,"r_status":rs,"p_control_status":ps,"confirm_status":s,"idempotency_key_hashes":{k:recorder.idempotency_key_hash(v) for k,v in (("fixture",fixture_key),("r_refund",r_refund_key),("p_control",p_control_key),("confirm",confirm_key))}}

def main(argv=None):
    p=argparse.ArgumentParser(prog="cross-account-application-fee-refund"); p.add_argument("experiment"); p.add_argument("--fixture-idempotency-key",required=True); p.add_argument("--recipient-principal",required=True); p.add_argument("--recipient-account-id",required=True); p.add_argument("--recipient-refund-idempotency-key",required=True); p.add_argument("--p-control-idempotency-key",required=True); p.add_argument("--confirm-idempotency-key",required=True); p.add_argument("--base-url",default=REAL_BASE); p.add_argument("--timeout",type=float,default=30); p.add_argument("--allow-test-mode-mutation",action="store_true"); a=p.parse_args(argv); print(json.dumps(run(a.experiment,a.fixture_idempotency_key,a.recipient_refund_idempotency_key,a.p_control_idempotency_key,a.confirm_idempotency_key,a.recipient_principal,a.recipient_account_id,a.base_url,a.timeout,allow_test_mode_mutation=a.allow_test_mode_mutation,approval_token=os.environ.get("TRYSEC_ALLOW_TEST_MODE_MUTATION")),sort_keys=True))
if __name__=="__main__": main()
