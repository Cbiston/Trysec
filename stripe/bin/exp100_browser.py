"""Read-only browser fetch of a user-provided Checkout test session."""
from __future__ import annotations

import http.server
import json
import os
import shutil
import ssl
import subprocess
import tempfile
import threading
from pathlib import Path

import credentials
from exp096_origin import make_certificate

ROOT = Path(__file__).resolve().parents[1]
ACCOUNT_C = "acct_1UKvXNHtfwfF0LSH"

PAGE = r'''<!doctype html><meta charset="utf-8"><pre id="result">running</pre><script>
(async()=>{
 const capture=async x=>fetch('/capture',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(x)});
 try{
  const cfg=await(await fetch('/config',{cache:'no-store'})).json();
  const body=new URLSearchParams({eid:'NA','tax_region[country]':'ZM',key:cfg.key});
  const r=await fetch('https://api.stripe.com/v1/payment_pages/'+encodeURIComponent(cfg.session),{
   method:'POST',mode:'cors',credentials:'omit',headers:{'Accept':'application/json','Content-Type':'application/x-www-form-urlencoded'},
   body:body.toString(),signal:AbortSignal.timeout(20000)});
  const headers=Object.fromEntries(r.headers.entries()),text=await r.text();let data={};try{data=JSON.parse(text)}catch{}
  const pi=data.payment_intent&&typeof data.payment_intent==='object'?data.payment_intent:null;
  const hasSecret=(x)=>{if(!x||typeof x!=='object')return false;if(Array.isArray(x))return x.some(hasSecret);return Object.entries(x).some(([k,v])=>k==='client_secret'&&typeof v==='string'||hasSecret(v))};
  const result={fetch_outcome:'resolved',status:r.status,readable_body:true,body_top_level_fields:Object.keys(data),
   response_object:data.object??null,account_matches_C:data.account_settings?.account_id===cfg.account,
   livemode:data.livemode??null,session_status:data.status??null,payment_status:data.payment_status??null,
   payment_intent_present:!!pi,payment_intent_status:pi?.status??null,payment_intent_amount_cents:Number.isInteger(pi?.amount)?pi.amount:null,
   payment_intent_currency:pi?.currency??null,client_secret_present:hasSecret(data),error_code:data.error?.code??null,error_type:data.error?.type??null,
   cors_allow_origin:headers['access-control-allow-origin']??null,cors_allow_credentials:headers['access-control-allow-credentials']??null};
  await capture(result);document.getElementById('result').textContent=JSON.stringify(result);
 }catch(e){const result={fetch_outcome:'rejected',error_type:String(e&&e.name||'Error')};await capture(result);document.getElementById('result').textContent=JSON.stringify(result)}
})();</script>'''


class Handler(http.server.BaseHTTPRequestHandler):
    session = ""
    key = ""
    account = ""
    captured = None
    result = None

    def do_GET(self):
        if self.path == "/config":
            body = json.dumps({"session": self.session, "key": self.key, "account": self.account}).encode()
            ctype = "application/json"
        elif self.path == "/":
            body = PAGE.encode()
            ctype = "text/html; charset=utf-8"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        if self.path == "/":
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; connect-src 'self' https://api.stripe.com; base-uri 'none'; frame-ancestors 'none'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != "/capture":
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length", "0"))
        if length > 50000:
            self.send_error(413)
            return
        try:
            result = json.loads(self.rfile.read(length))
            if not isinstance(result, dict):
                raise ValueError("capture must be an object")
            type(self).result = result
        except Exception:
            self.send_error(400)
            return
        body = b'{"saved":true}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        type(self).captured.set()

    def log_message(self, *_args):
        pass


def main():
    session = os.environ.get("EXP100_SESSION_ID", "")
    if not session.startswith("cs_test_") or len(session) < 20:
        raise ValueError("provide the user-authorized test session via EXP100_SESSION_ID")
    key = credentials.require(ROOT, "CONNECTED_C_PUBLISHABLE", "test")
    if not key.startswith("pk_test_"):
        raise PermissionError("C test publishable key required")
    browser = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    if not browser:
        raise RuntimeError("Chrome/Chromium executable unavailable")
    runtime = Path(tempfile.mkdtemp(prefix="trysec-exp100-https-"))
    os.chmod(runtime, 0o700)
    profile = runtime / "chrome-profile"
    profile.mkdir(mode=0o700)
    cert_path, _key_path, pin, _fingerprint = make_certificate(runtime)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(certfile=str(cert_path), keyfile=str(runtime / "localhost-key.pem"))
    server.socket = tls.wrap_socket(server.socket, server_side=True)
    Handler.session, Handler.key, Handler.account = session, key, ACCOUNT_C
    Handler.captured, Handler.result = threading.Event(), None
    origin = f"https://localhost:{server.server_address[1]}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    command = [browser, "--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
               f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
               "--disable-background-networking", f"--ignore-certificate-errors-spki-list={pin}", origin]
    process = None
    try:
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        if not Handler.captured.wait(35):
            raise RuntimeError("browser did not submit sanitized response metadata within 35 seconds")
    finally:
        if process is not None and process.poll() is None:
            import signal
            try:
                os.killpg(process.pid, signal.SIGTERM)
                process.wait(timeout=3)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        server.shutdown()
        server.server_close()
        shutil.rmtree(runtime, ignore_errors=True)
    result = Handler.result or {"fetch_outcome": "missing_capture"}
    result.update({"principal": "C", "origin": origin, "browser_credentials": "omit", "mutation": False,
                   "session_reference": "user-provided URL; ID withheld from output"})
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
