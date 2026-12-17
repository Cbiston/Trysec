"""Read-only field-path/type inventory for the D Checkout session; never captures values."""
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
ACCOUNT_D = "acct_1UKhgZHtfw3izPe4"
SESSION = os.environ.get("EXP103_SESSION_ID", "")
PAGE = r'''<!doctype html><meta charset="utf-8"><script>
(async()=>{
 const send=async x=>fetch('/capture',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(x)});
 try{
  const c=await(await fetch('/config',{cache:'no-store'})).json();
  const form=new URLSearchParams({eid:'NA','tax_region[country]':'ZM',key:c.key});
  const r=await fetch('https://api.stripe.com/v1/payment_pages/'+encodeURIComponent(c.session),{method:'POST',mode:'cors',credentials:'omit',headers:{'Accept':'application/json','Content-Type':'application/x-www-form-urlencoded'},body:form.toString(),signal:AbortSignal.timeout(20000)});
  const text=await r.text();let d={};try{d=JSON.parse(text)}catch{}
  const kind=x=>x===null?'null':Array.isArray(x)?'array':typeof x;
  const fields=[];const walk=(x,p)=>{fields.push({path:p||'$ ',type:kind(x)});if(x&&typeof x==='object')for(const [k,v] of Object.entries(x))walk(v,p?p+'.'+k:k)};
  walk(d,'');
  const pi=d.payment_intent&&typeof d.payment_intent==='object'?d.payment_intent:null;
  await send({fetch_outcome:'resolved',status:r.status,readable_body:true,response_object:d.object??null,account_matches_D:d.account_settings?.account_id===c.account,livemode:d.livemode??null,session_status:d.status??null,payment_status:d.payment_status??null,payment_intent_status:pi?.status??null,client_secret_field_present:fields.some(x=>x.path.endsWith('client_secret')),field_count:fields.length,fields});
 }catch(e){await send({fetch_outcome:'rejected',error_type:String(e&&e.name||'Error')})}
})();</script>'''


class Handler(http.server.BaseHTTPRequestHandler):
    key = ""
    captured = None
    ready = None

    def do_GET(self):
        if self.path == "/config":
            body, ctype = json.dumps({"session": SESSION, "key": self.key, "account": ACCOUNT_D}).encode(), "application/json"
        elif self.path == "/":
            body, ctype = PAGE.encode(), "text/html; charset=utf-8"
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
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size > 500000:
                raise ValueError
            value = json.loads(self.rfile.read(size))
            if not isinstance(value, dict):
                raise ValueError
            type(self).captured = value
            type(self).ready.set()
        except Exception:
            self.send_error(400)
            return
        body = b'{"saved":true}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


def main():
    if not SESSION.startswith("cs_test_") or len(SESSION) < 20:
        raise ValueError("provide the user-authorized D test session via EXP103_SESSION_ID")
    key = credentials.require(ROOT, "CONNECTED_D_PUBLISHABLE", "test")
    if not key.startswith("pk_test_"):
        raise PermissionError("D test publishable key required")
    browser = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    if not browser:
        raise RuntimeError("Chrome/Chromium executable unavailable")
    runtime = Path(tempfile.mkdtemp(prefix="trysec-exp103-https-"))
    os.chmod(runtime, 0o700)
    profile = runtime / "chrome-profile"
    profile.mkdir(mode=0o700)
    cert, _key_path, pin, _fingerprint = make_certificate(runtime)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(certfile=str(cert), keyfile=str(runtime / "localhost-key.pem"))
    server.socket = tls.wrap_socket(server.socket, server_side=True)
    Handler.key, Handler.captured, Handler.ready = key, None, threading.Event()
    origin = f"https://localhost:{server.server_address[1]}"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    command = [browser, "--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
               f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
               "--disable-background-networking", f"--ignore-certificate-errors-spki-list={pin}", origin]
    process = None
    try:
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        if not Handler.ready.wait(35):
            raise RuntimeError("browser did not submit sanitized field metadata within 35 seconds")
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
    result = Handler.captured or {"fetch_outcome": "missing_capture"}
    result.update({"principal": "D", "origin_type": "controlled unrelated HTTPS localhost origin", "browser_credentials": "omit", "mutation": False,
                   "session_reference": "user-provided URL; ID withheld from output"})
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
