#!/usr/bin/env python3
"""Serve an inert EXP-096 review page from a temporary HTTPS localhost origin."""
from __future__ import annotations

import argparse
import base64
import hashlib
import http.server
import os
import shutil
import ssl
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID


PAGE = """<!doctype html>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width">
<title>EXP-096 local origin review</title>
<style>body{font:16px system-ui;max-width:760px;margin:3rem auto;padding:0 1rem;color:#222}code,pre{background:#f3f4f6;padding:.2rem .4rem;border-radius:4px}li{margin:.5rem 0}.ok{color:#176b32}</style>
<h1>EXP-096 local HTTPS origin</h1>
<p class="ok"><strong>Review page only: no Stripe request has been sent.</strong></p>
<ul>
<li>Origin: <code id="origin"></code></li>
<li>Certificate subject: <code>CN=localhost</code></li>
<li>Subject alternative name: <code>DNS:localhost</code></li>
<li>Certificate: temporary, self-signed, generated for this local review.</li>
<li>Browser trust exception: scoped to this certificate's public key in a dedicated Chrome profile. Stripe TLS verification remains enabled.</li>
<li>Page behavior: static HTML; no scripts, cookies, or outbound requests.</li>
</ul>
<p>Inspect this page and its certificate before deciding whether to proceed with any experiment request.</p>
<script>document.getElementById('origin').textContent=location.origin;</script>
"""


class QuietHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGE.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args):
        pass


def make_certificate(directory: Path):
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.now(timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    key_path, cert_path = directory / "localhost-key.pem", directory / "localhost-cert.pem"
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    os.chmod(key_path, 0o600)
    os.chmod(cert_path, 0o600)
    spki = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    pin = base64.b64encode(hashlib.sha256(spki).digest()).decode("ascii")
    fingerprint = cert.fingerprint(hashes.SHA256()).hex()
    return cert_path, key_path, pin, fingerprint


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-browser", action="store_true", help="serve only; do not launch Chrome")
    args = parser.parse_args()

    runtime = Path(tempfile.mkdtemp(prefix="trysec-exp096-https-"))
    os.chmod(runtime, 0o700)
    cert_path, key_path, pin, fingerprint = make_certificate(runtime)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), QuietHandler)
    server.daemon_threads = True
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(certfile=str(cert_path), keyfile=str(key_path))
    server.socket = tls.wrap_socket(server.socket, server_side=True)
    origin = f"https://localhost:{server.server_address[1]}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    chrome = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    profile = runtime / "chrome-profile"
    profile.mkdir(mode=0o700)
    print(f"origin: {origin}", flush=True)
    print(f"certificate SHA-256: {fingerprint}", flush=True)
    print("certificate SAN: DNS:localhost", flush=True)
    print(f"Chrome profile: {profile}", flush=True)
    print("Stripe requests sent: 0", flush=True)
    print("Press Ctrl-C here to stop the server and remove its temporary key and profile.", flush=True)

    if not args.no_browser:
        if not chrome:
            server.shutdown()
            raise SystemExit("Chrome/Chromium unavailable; use --no-browser and inspect the origin manually")
        import subprocess
        command = [chrome, "--new-window", f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
                   f"--ignore-certificate-errors-spki-list={pin}", origin]
        subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    try:
        while True:
            threading.Event().wait(3600)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
        shutil.rmtree(runtime)


if __name__ == "__main__":
    main()
