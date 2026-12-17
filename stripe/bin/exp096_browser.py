"""Browser-enforced, read-only EXP-096 Checkout-session CORS test."""
from __future__ import annotations
import html, http.server, json, os, shutil, socketserver, stat, subprocess, tempfile, threading, time
from pathlib import Path
import credentials

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "experiments" / "EXP-096"
SESSION = "cs_test_a1qaYs7XZa7RzO9l569tyD8mwe6JDO1uaBb1Qg26csPL2IqEvfAvxLqmc2"
EXPECTED_ACCOUNT = "acct_1UKhgZHtfw3izPe4"
HTML_PAGE = r'''<!doctype html><meta charset="utf-8"><pre id="result">waiting</pre><script>
(async()=>{const out=document.getElementById('result');try{
 const cfg=await (await fetch('/config')).json();
 const form=new URLSearchParams({eid:'NA','tax_region[country]':'ZM',key:cfg.key});
 const response=await fetch('https://api.stripe.com/v1/payment_pages/'+encodeURIComponent(cfg.session),{
   method:'POST',mode:'cors',credentials:'omit',
   headers:{'Accept':'application/json','Content-Type':'application/x-www-form-urlencoded'},body:form.toString()
 });
 const body=await response.text();
 const names=[]; try{const parsed=JSON.parse(body); const walk=(x,p='')=>{if(x&&typeof x==='object'){for(const [k,v] of Object.entries(x)){names.push(p+k);walk(v,p+k+'.')}}};walk(parsed)}catch{}
 out.textContent=JSON.stringify({fetch_outcome:'resolved',status:response.status,
   cors:{allow_origin:response.headers.get('access-control-allow-origin'),allow_credentials:response.headers.get('access-control-allow-credentials'),expose_headers:response.headers.get('access-control-expose-headers')},
   body_text:body,field_paths:[...new Set(names)]},null,2);
 }catch(e){out.textContent=JSON.stringify({fetch_outcome:'rejected',error_type:String(e&&e.name||'Error')},null,2)}})();
</script>'''

def private_dir():
    path=credentials.private_root()/"exp096-raw"
    path.mkdir(mode=0o700,parents=True,exist_ok=True); os.chmod(path,0o700)
    if path.is_symlink() or stat.S_IMODE(path.stat().st_mode)!=0o700: raise PermissionError("private capture directory must be a real 0700 directory")
    return path

class Handler(http.server.BaseHTTPRequestHandler):
    key=""
    def do_GET(self):
        if self.path=="/config":
            body=json.dumps({"session":SESSION,"key":self.key}).encode()
            self.send_response(200); self.send_header("Content-Type","application/json"); self.send_header("Cache-Control","no-store"); self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
        else:
            body=HTML_PAGE.encode(); self.send_response(200); self.send_header("Content-Type","text/html; charset=utf-8"); self.send_header("Cache-Control","no-store"); self.send_header("Content-Length",str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self,*_args): pass

def main():
    key=credentials.require(ROOT,"CONNECTED_D_PUBLISHABLE","test")
    if not key.startswith("pk_test_"): raise PermissionError("D test publishable key required")
    Handler.key=key
    server=socketserver.TCPServer(("127.0.0.1",0),Handler); server.timeout=0.5
    thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    browser=shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    if not browser: raise RuntimeError("Chrome/Chromium executable unavailable")
    with tempfile.TemporaryDirectory(prefix="exp096-chrome-") as profile:
        cmd=[browser,"--headless=new","--no-sandbox","--disable-gpu","--disable-dev-shm-usage",f"--user-data-dir={profile}","--no-first-run","--no-default-browser-check","--virtual-time-budget=15000","--dump-dom",f"http://127.0.0.1:{server.server_address[1]}/"]
        result=subprocess.run(cmd,capture_output=True,text=True,timeout=45)
    server.shutdown(); server.server_close()
    marker='<pre id="result">'; start=result.stdout.find(marker)
    if start<0: raise RuntimeError("headless browser did not return the experiment result element")
    start+=len(marker); end=result.stdout.find("</pre>",start)
    result_text=html.unescape(result.stdout[start:end])
    observed=json.loads(result_text)
    stamp=time.strftime("%Y%m%dT%H%M%S",time.gmtime())+f"{time.time_ns()%1_000_000_000:09d}Z"
    raw_path=private_dir()/f"{stamp}.json"
    envelope={"origin":f"http://127.0.0.1:{server.server_address[1]}","request":"POST /v1/payment_pages/{session_id}","browser_credentials":"omit","session_id":SESSION,"publishable_key":"[D test publishable key used; value omitted]","browser_result":observed}
    fd=os.open(raw_path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w",encoding="utf-8") as f: json.dump(envelope,f,indent=2,sort_keys=True); f.write("\n")
    os.chmod(raw_path,0o600)
    body_text=observed.get("body_text","")
    try: body=json.loads(body_text)
    except Exception: body={}
    pi=body.get("payment_intent") if isinstance(body,dict) else None
    client_secret_exposed=isinstance(pi,dict) and isinstance(pi.get("client_secret"),str)
    account=body.get("account_settings",{}).get("account_id") if isinstance(body,dict) else None
    livemode=body.get("livemode") if isinstance(body,dict) else None
    safe={"experiment":"EXP-096","hypothesis":"HYP-056-A-A-A","principal":"D","origin":envelope["origin"],"request_method":"POST","request_path":"/v1/payment_pages/{session_id}","session_id":SESSION,"credentials_mode":"omit","status":observed.get("status"),"fetch_outcome":observed.get("fetch_outcome"),"cors":observed.get("cors",{}),"response_body_readable":observed.get("fetch_outcome")=="resolved","client_secret_field_present":client_secret_exposed,"response_account_id":account,"response_livemode":livemode,"response_object":body.get("object") if isinstance(body,dict) else None,"response_status":body.get("status") if isinstance(body,dict) else None,"field_paths":observed.get("field_paths",[]),"private_raw_capture":str(raw_path)}
    reqdir=EXP/"requests"; reqdir.mkdir(exist_ok=True); resdir=EXP/"responses"; resdir.mkdir(exist_ok=True)
    reqfile=reqdir/f"REQ-001-{stamp}.json"; resfile=resdir/f"OBS-001-{stamp}.json"
    reqfile.write_text(json.dumps({k:safe[k] for k in ("experiment","hypothesis","principal","origin","request_method","request_path","session_id","credentials_mode","status","fetch_outcome")}|{"secret_values_persisted":False,"response_evidence":str(resfile.relative_to(ROOT))},indent=2,sort_keys=True)+"\n")
    resfile.write_text(json.dumps(safe,indent=2,sort_keys=True)+"\n")
    expdoc=json.loads((EXP/"experiment.json").read_text()); expdoc["request_records"]=[str(reqfile.relative_to(ROOT))]; expdoc["evidence_records"]=[str(resfile.relative_to(ROOT))]; expdoc["principals"]=["D"]; expdoc["target_objects"]=["D test Checkout Session","associated D test PaymentIntent","controlled unrelated browser origin"]; (EXP/"experiment.json").write_text(json.dumps(expdoc,indent=2)+"\n")
    print(json.dumps({"fetch_outcome":safe["fetch_outcome"],"status":safe["status"],"response_body_readable":safe["response_body_readable"],"client_secret_field_present":client_secret_exposed,"response_account_matches_D":account==EXPECTED_ACCOUNT,"response_livemode":livemode,"allow_origin":safe["cors"].get("allow_origin"),"allow_credentials":safe["cors"].get("allow_credentials"),"sanitized_evidence":str(resfile.relative_to(ROOT)),"private_capture":str(raw_path),"private_capture_mode":f"{stat.S_IMODE(raw_path.stat().st_mode):04o}"},sort_keys=True))
    print(f"inspect privately: less -- {raw_path}")

if __name__=="__main__": main()
