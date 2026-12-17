"""Read-only browser CORS check for an owned D test PaymentIntent."""
from __future__ import annotations

import http.server
import json
import os
import shutil
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import credentials
from exp096_origin import make_certificate

ROOT = Path(__file__).resolve().parents[1]
PI_ID = "pi_3UVoh1Htfw3izPe407EHu918"

PAGE = r'''<!doctype html><meta charset="utf-8"><pre id="result">running</pre><script>
(async()=>{
 const capture=async x=>fetch('/capture',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(x)});
 try {
  const cfg=await (await fetch('/config',{cache:'no-store'})).json();
  const url='https://api.stripe.com/v1/payment_intents/'+encodeURIComponent(cfg.pi)+'?key='+encodeURIComponent(cfg.key);
  const r=await fetch(url,{method:'GET',mode:'cors',credentials:'omit',headers:{'Accept':'application/json'},signal:AbortSignal.timeout(20000)});
  const headers=Object.fromEntries(r.headers.entries());
  const text=await r.text();
  let body={}; try{body=JSON.parse(text)}catch{}
  const summary={fetch_outcome:'resolved',status:r.status,readable_body:true,
   body_top_level_fields:Object.keys(body),response_object:body.object??null,
   error_code:body.error?.code??null,error_type:body.error?.type??null,
   client_secret_present:Object.prototype.hasOwnProperty.call(body,'client_secret'),
   payment_intent_fields:['amount','currency','status','livemode'].filter(k=>Object.prototype.hasOwnProperty.call(body,k)),
   amount_cents:Number.isInteger(body.amount)?body.amount:null,currency:body.currency??null,
   payment_intent_status:body.status??null,livemode:body.livemode??null,
   cors_allow_origin:headers['access-control-allow-origin']??null,
   cors_allow_credentials:headers['access-control-allow-credentials']??null};
  await capture(summary); document.getElementById('result').textContent=JSON.stringify(summary);
 }catch(e){const summary={fetch_outcome:'rejected',error_type:String(e&&e.name||'Error')};await capture(summary);document.getElementById('result').textContent=JSON.stringify(summary)}
})();</script>'''


class Handler(http.server.BaseHTTPRequestHandler):
    key = ""
    origin = ""
    capture_result = None
    captured = None

    def do_GET(self):
        if self.path == "/config":
            body = json.dumps({"pi": PI_ID, "key": self.key}).encode()
            content_type = "application/json"
        elif self.path == "/":
            body = PAGE.encode()
            content_type = "text/html; charset=utf-8"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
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
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("capture must be an object")
            type(self).capture_result = payload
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
    key = credentials.require(ROOT, "CONNECTED_D_PUBLISHABLE", "test")
    if not key.startswith("pk_test_"):
        raise PermissionError("D test publishable key required")
    browser = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    if not browser:
        raise RuntimeError("Chrome/Chromium executable unavailable")

    runtime = Path(tempfile.mkdtemp(prefix="trysec-exp099-https-"))
    os.chmod(runtime, 0o700)
    profile = runtime / "chrome-profile"
    profile.mkdir(mode=0o700)
    cert_path, key_path, pin, _fingerprint = make_certificate(runtime)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
    server.socket = tls.wrap_socket(server.socket, server_side=True)
    Handler.key = key
    Handler.origin = f"https://localhost:{server.server_address[1]}"
    Handler.captured = threading.Event()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    command = [browser, "--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
               f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
               "--disable-background-networking", f"--ignore-certificate-errors-spki-list={pin}", Handler.origin]
    process = None
    try:
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        if not Handler.captured.wait(35):
            raise RuntimeError("browser did not submit a sanitized result within 35 seconds")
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
    result = Handler.capture_result or {"fetch_outcome": "missing_capture"}
    result.update({"principal": "D", "mode": "test", "origin": Handler.origin,
                   "request_method": "GET", "request_path": "/v1/payment_intents/{payment_intent_id}",
                   "client_secret_sent": False, "browser_credentials": "omit",
                   "raw_body_saved": False, "mutation": False})
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
