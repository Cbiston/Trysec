"""Send one read-only EXP-097 Checkout request from a temporary HTTPS localhost origin."""
from __future__ import annotations

import base64
import hashlib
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
import time
from pathlib import Path

import credentials
from exp096_origin import make_certificate

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "experiments" / "EXP-097"
SESSION = os.environ.get("EXP097_SESSION_ID", "cs_test_a1qaYs7XZa7RzO9l569tyD8mwe6JDO1uaBb1Qg26csPL2IqEvfAvxLqmc2")
ACCOUNT = "acct_1UKhgZHtfw3izPe4"

PAGE = r'''<!doctype html><meta charset="utf-8"><pre id="result">running</pre><script>
(async()=>{
 const sendCapture=async x=>{await fetch('/capture',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(x)});};
 try {
  const cfg=await (await fetch('/config',{cache:'no-store'})).json();
  const form=new URLSearchParams({eid:'NA','tax_region[country]':'ZM',key:cfg.key});
  const r=await fetch('https://api.stripe.com/v1/payment_pages/'+encodeURIComponent(cfg.session),{
   method:'POST',mode:'cors',credentials:'omit',
   headers:{'Accept':'application/json','Content-Type':'application/x-www-form-urlencoded'},body:form.toString(),signal:AbortSignal.timeout(20000)
  });
  const text=await r.text(), headers=Object.fromEntries(r.headers.entries());
  await sendCapture({fetch_outcome:'resolved',status:r.status,headers,body_text:text});
  let data={},secretPaths=[]; try {data=JSON.parse(text); const walk=(x,p='')=>{if(x&&typeof x==='object')for(const [k,v] of Object.entries(x)){if(k==='client_secret'&&typeof v==='string')secretPaths.push(p+k);walk(v,p+k+'.')}};walk(data)} catch {}
  document.getElementById('result').textContent=JSON.stringify({fetch_outcome:'resolved',status:r.status,
   readable_body:true,body_top_level_fields:Object.keys(data),client_secret_field_present:secretPaths.length>0,
   client_secret_field_paths:secretPaths,account_id:data?.account_settings?.account_id??null,
   livemode:data?.livemode??null,response_object:data?.object??null,response_status:data?.status??null,
   cors_allow_origin:headers['access-control-allow-origin']??null,
   cors_allow_credentials:headers['access-control-allow-credentials']??null},null,2);
 } catch(e) {
  const safe={fetch_outcome:'rejected',error_type:String(e&&e.name||'Error')}; await sendCapture(safe);
  document.getElementById('result').textContent=JSON.stringify({fetch_outcome:'rejected',error_type:safe.error_type});
 }
})();</script>'''


def private_dir():
    path = credentials.private_root() / "exp097-raw"
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    if path.is_symlink() or stat.S_IMODE(path.stat().st_mode) != 0o700:
        raise PermissionError("private capture directory must be a real 0700 directory")
    return path


class Handler(http.server.BaseHTTPRequestHandler):
    key = ""
    origin = ""
    capture = None

    def do_GET(self):
        if self.path == "/config":
            body = json.dumps({"session": SESSION, "key": self.key}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
        elif self.path == "/":
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; connect-src 'self' https://api.stripe.com; base-uri 'none'; frame-ancestors 'none'")
        else:
            self.send_error(404)
            return
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != "/capture":
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length", "0"))
        if length > 2_000_000:
            self.send_error(413)
            return
        try:
            payload = json.loads(self.rfile.read(length))
            type(self).capture(payload)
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
    key = credentials.require(ROOT, "CONNECTED_D_PUBLISHABLE", "test")
    if not key.startswith("pk_test_"):
        raise PermissionError("D test publishable key required")
    browser = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    if not browser:
        raise RuntimeError("Chrome/Chromium executable unavailable")

    runtime = Path(tempfile.mkdtemp(prefix="trysec-exp097-https-"))
    os.chmod(runtime, 0o700)
    profile = runtime / "chrome-profile"
    profile.mkdir(mode=0o700)
    cert_path, key_path, pin, fingerprint = make_certificate(runtime)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
    server.socket = tls.wrap_socket(server.socket, server_side=True)
    origin = f"https://localhost:{server.server_address[1]}"
    Handler.key, Handler.origin = key, origin

    stamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime()) + f"{time.time_ns() % 1_000_000_000:09d}Z"
    raw_path = private_dir() / f"{stamp}.json"
    request_numbers = [int(p.stem.split("-")[1]) for p in (EXP / "requests").glob("REQ-*.json") if p.stem.split("-")[-1].isdigit()]
    request_id = f"REQ-{max(request_numbers, default=0) + 1:03d}"
    evidence_id = f"OBS-{max(request_numbers, default=0) + 1:03d}"
    capture_event = threading.Event()

    def save_capture(payload):
        envelope = {"experiment": "EXP-097", "hypothesis": "HYP-056-A-A-A", "origin": origin,
                    "request": "POST /v1/payment_pages/{session_id}", "session_id": SESSION,
                    "browser_credentials": "omit", "response_representation": "browser-readable response",
                    "response": payload}
        fd = os.open(raw_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(envelope, f, indent=2, sort_keys=True)
            f.write("\n")
        os.chmod(raw_path, 0o600)
        Handler.capture_result = payload
        capture_event.set()

    Handler.capture = save_capture
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    command = [browser, "--headless=new", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
               f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
               "--disable-background-networking", f"--ignore-certificate-errors-spki-list={pin}", origin]
    browser_process = None
    try:
        browser_process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        if not capture_event.wait(35):
            raise RuntimeError("browser did not submit a response capture within 35 seconds")
    finally:
        if browser_process is not None and browser_process.poll() is None:
            import signal
            try:
                os.killpg(browser_process.pid, signal.SIGTERM)
                browser_process.wait(timeout=3)
            except (ProcessLookupError, subprocess.TimeoutExpired):
                try:
                    os.killpg(browser_process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        server.shutdown()
        server.server_close()
        shutil.rmtree(runtime, ignore_errors=True)
    browser_exit_code = browser_process.returncode if browser_process else None

    payload = Handler.capture_result
    body = {}
    if payload.get("fetch_outcome") == "resolved":
        try:
            body = json.loads(payload.get("body_text", "{}"))
        except json.JSONDecodeError:
            pass
    secrets = []
    def find_secrets(value, prefix=""):
        if isinstance(value, dict):
            for name, child in value.items():
                if name == "client_secret" and isinstance(child, str):
                    secrets.append(prefix + name)
                find_secrets(child, prefix + name + ".")
        elif isinstance(value, list):
            for index, child in enumerate(value):
                find_secrets(child, prefix + str(index) + ".")
    find_secrets(body)
    headers = payload.get("headers", {})
    summary = {"experiment": "EXP-097", "hypothesis": "HYP-056-A-A-A", "principal": "D",
               "origin": origin, "request_method": "POST", "request_path": "/v1/payment_pages/{session_id}",
               "session_id": SESSION, "browser_credentials": "omit", "fetch_outcome": payload.get("fetch_outcome"),
               "status": payload.get("status"), "response_body_readable": payload.get("fetch_outcome") == "resolved",
               "response_object": body.get("object"), "response_account_id": body.get("account_settings", {}).get("account_id"),
               "response_livemode": body.get("livemode"), "client_secret_field_present": bool(secrets),
               "client_secret_field_paths": secrets, "cors_allow_origin": headers.get("access-control-allow-origin"),
               "cors_allow_credentials": headers.get("access-control-allow-credentials"),
               "account_matches_D": body.get("account_settings", {}).get("account_id") == ACCOUNT,
               "private_raw_capture": str(raw_path)}

    reqdir, resdir = EXP / "requests", EXP / "responses"
    reqdir.mkdir(exist_ok=True)
    resdir.mkdir(exist_ok=True)
    reqfile, resfile = reqdir / f"{request_id}.json", resdir / f"{evidence_id}.json"
    got_http_response = payload.get("fetch_outcome") == "resolved"
    request_record = {"request_id": request_id, "experiment_id": "EXP-097", "hypothesis_id": "HYP-056-A-A-A",
                      "principal": "D", "state": "response_received" if got_http_response else "interrupted",
                      "response_missing": not got_http_response,
                      "method": "POST", "path": summary["request_path"], "origin": origin,
                      "credentials_mode": "omit", "session_id": SESSION,
                      "response": {"status": summary["status"], "raw_artifact": str(raw_path)}}
    if not got_http_response:
        request_record["outcome"] = "ambiguous"
        request_record["error_type"] = payload.get("error_type", "FetchError")
    reqfile.write_text(json.dumps(request_record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    resfile.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    expfile = EXP / "experiment.json"
    expdoc = json.loads(expfile.read_text())
    expdoc.update({"lifecycle": "active", "preparation_only": False, "principals": ["D"],
                   "target_objects": ["D test Checkout Session", "associated D test PaymentIntent", "controlled HTTPS localhost origin"]})
    expdoc.setdefault("request_records", []).append(str(reqfile.relative_to(ROOT)))
    expdoc.setdefault("evidence_records", []).append(str(resfile.relative_to(ROOT)))
    expfile.write_text(json.dumps(expdoc, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"request_id": request_id, "origin": origin, "certificate_sha256": fingerprint, **summary,
                      "private_capture_mode": format(stat.S_IMODE(raw_path.stat().st_mode), "04o"),
                      "browser_exit_code": browser_exit_code,
                      "sanitized_evidence": str(resfile.relative_to(ROOT))}, sort_keys=True))


if __name__ == "__main__":
    main()
