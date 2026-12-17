"""Run the single normal-origin, read-only EXP-091 PaymentIntent control."""
from __future__ import annotations
import argparse, json, os, stat, time, urllib.parse, urllib.request
from pathlib import Path
import credentials

ROOT = Path(__file__).resolve().parents[1]
EXP = ROOT / "experiments" / "EXP-091"
RESOURCE = "pi_3UVoh1Htfw3izPe407EHu918"
EXPERIMENT = "EXP-091"
PRINCIPAL = "D"

def redact(value):
    sensitive = ("secret", "token", "captcha", "rqdata", "hosted_url", "url", "email", "name", "phone", "address")
    if isinstance(value, dict):
        return {k: "[REDACTED]" if any(x in k.lower() for x in sensitive) else redact(v) for k, v in value.items()}
    if isinstance(value, list): return [redact(v) for v in value]
    return value

def private_raw_dir():
    path = credentials.private_root() / "exp091-raw"
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    if path.is_symlink() or stat.S_IMODE(path.stat().st_mode) != 0o700:
        raise PermissionError("raw capture directory must be a real 0700 directory")
    return path

def save_raw_local(stamp, status, headers, body):
    path = private_raw_dir() / f"{stamp}.http"
    response_headers = "".join(f"{key}: {value}\r\n" for key, value in headers)
    payload = f"HTTP/1.1 {status}\r\n".encode("ascii") + response_headers.encode("utf-8") + b"\r\n" + body
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(payload)
    os.chmod(path, 0o600)
    return path

def raw_local_synthetic_test(no_origin=False):
    stamp = "synthetic-" + time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    body = b'{"id":"pi_synthetic","client_secret":"synthetic-secret-value"}\n'
    headers = [("Content-Type", "application/json"), ("X-Synthetic", "true")]
    path = save_raw_local(stamp, 200, headers, body)
    saved = path.read_bytes()
    if b"X-Synthetic: true" not in saved or body not in saved:
        raise RuntimeError("synthetic raw capture verification failed")
    if stat.S_IMODE(path.stat().st_mode) != 0o600 or stat.S_IMODE(path.parent.stat().st_mode) != 0o700:
        raise PermissionError("synthetic raw capture permissions are incorrect")
    print(f"synthetic raw response saved: {path}")
    print(f"inspect locally: less -- {path}")
    print(f"synthetic verification: variant={'no-origin' if no_origin else 'origin-present'}, headers, full body, directory 0700, file 0600")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--origin", help="Origin header value; defaults to https://buy.stripe.com")
    parser.add_argument("--no-origin", action="store_true", help="omit the Origin header")
    parser.add_argument("--raw-local", action="store_true", help="save complete response headers and body in the private local capture directory")
    parser.add_argument("--synthetic-test", action="store_true", help="verify private raw capture using synthetic data without network access")
    args = parser.parse_args()
    if args.no_origin and args.origin:
        parser.error("--no-origin cannot be combined with --origin")
    if args.synthetic_test:
        raw_local_synthetic_test(args.no_origin)
        return
    secret = credentials.load_client_secret(EXPERIMENT, RESOURCE, PRINCIPAL, "test")
    publishable = credentials.require(ROOT, "CONNECTED_D_PUBLISHABLE", "test")
    query = urllib.parse.urlencode({"client_secret": secret, "key": publishable})
    url = f"https://api.stripe.com/v1/payment_intents/{RESOURCE}?{query}"
    origin = None if args.no_origin else (args.origin or "https://buy.stripe.com")
    request_headers = {"Accept": "application/json", "Referer": "https://buy.stripe.com/"}
    if origin is not None:
        request_headers["Origin"] = origin
    request = urllib.request.Request(url, headers=request_headers, method="GET")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            status = response.status
            raw_headers = list(response.headers.raw_items())
            headers = {k.lower(): v for k, v in raw_headers}
            raw = response.read()
    except urllib.error.HTTPError as exc:
        status = exc.code; raw_headers = list(exc.headers.raw_items()); headers = {k.lower(): v for k, v in raw_headers}; raw = exc.read()
    stamp = time.strftime("%Y%m%dT%H%M%S", time.gmtime()) + f"{time.time_ns() % 1_000_000_000:09d}Z"
    private = save_raw_local(stamp, status, raw_headers, raw) if args.raw_local else None
    try: body = json.loads(raw.decode("utf-8"))
    except Exception: body = {"non_json_response": True}
    variant = "no-origin" if args.no_origin else ("normal" if origin == "https://buy.stripe.com" else "altered")
    safe = {"experiment": EXPERIMENT, "principal": PRINCIPAL, "resource_id": RESOURCE, "method": "GET", "path": f"/v1/payment_intents/{RESOURCE}", "origin": origin, "origin_variant": variant, "status": status, "response_headers": {k: headers.get(k) for k in ("access-control-allow-origin", "access-control-allow-credentials", "access-control-expose-headers", "content-type", "stripe-version") if k in headers}, "response_body": redact(body)}
    out = EXP / "responses"; out.mkdir(exist_ok=True)
    evidence_id = {"normal": "OBS-035", "altered": "OBS-036", "no-origin": "OBS-037"}[variant]
    evidence = out / f"{evidence_id}-{stamp}.json"
    evidence.write_text(json.dumps(safe, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    req = EXP / "requests"; req.mkdir(exist_ok=True)
    (req / f"REQ-091-D-{variant.upper()}-{stamp}.json").write_text(json.dumps({"experiment": EXPERIMENT, "principal": PRINCIPAL, "method": "GET", "path": f"/v1/payment_intents/{RESOURCE}", "origin_variant": variant, "origin": origin, "origin_header_sent": origin is not None, "query_fields": ["client_secret", "key"], "secrets_not_persisted": True, "status": status, "evidence": str(evidence.relative_to(ROOT))}, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": status, "resource_id": RESOURCE, "principal": PRINCIPAL, "origin": origin, "origin_variant": variant, "access_control_allow_origin": headers.get("access-control-allow-origin"), "access_control_allow_credentials": headers.get("access-control-allow-credentials"), "redacted_body": redact(body), "evidence": str(evidence.relative_to(ROOT)), "raw_local_saved": bool(private)}, sort_keys=True))
    if private:
        print(f"raw response saved locally: {private}")
        print(f"inspect locally: less -- {private}")

if __name__ == "__main__": main()
