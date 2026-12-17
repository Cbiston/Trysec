"""Private, test-first credential and experiment-secret handling."""
from __future__ import annotations
import argparse, getpass, json, os, re, stat, sys
from pathlib import Path
import program_context

KNOWN_VARIABLES = ("STRIPE_SECRET_KEY", "STRIPE_PUBLISHABLE_KEY", "CONNECTED_C_SECRET", "CONNECTED_C_PUBLISHABLE", "CONNECTED_D_SECRET", "CONNECTED_D_PUBLISHABLE", "CONNECTED_U_SECRET", "CONNECTED_R_SECRET", "STRIPE_R_ACCOUNT_ID")
_KNOWN = set(KNOWN_VARIABLES)
_KEY = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_DYNAMIC = re.compile(r"^(?:CONNECTED_[A-Z][A-Z0-9_]*_SECRET|STRIPE_[A-Z][A-Z0-9_]*_ACCOUNT_ID)$")
_SECRET_NAME = re.compile(r"(?:^STRIPE_SECRET_KEY$|_SECRET$|_PUBLISHABLE$)")
_CLIENT_SECRET = re.compile(r"^pi_[A-Za-z0-9]+_secret_[A-Za-z0-9]+$")
PROGRAM_ID = "stripe"
_GENERIC_VARIABLE = re.compile(r"^[A-Z][A-Z0-9_]{1,63}$")

def _supported_variable(key):
    return key in _KNOWN or bool(_DYNAMIC.fullmatch(key)) or (PROGRAM_ID != "stripe" and bool(_GENERIC_VARIABLE.fullmatch(key)))

def _secret_variable(key):
    return bool(_SECRET_NAME.search(key)) or (PROGRAM_ID != "stripe" and bool(re.search(r"SECRET|TOKEN|KEY|PASSWORD|COOKIE|AUTH", key)))

class EnvFileError(Exception): pass

def private_root(): return Path.home() / ".config" / "trysec" / PROGRAM_ID
def _profile(profile):
    if profile not in {"test", "live"}: raise EnvFileError("profile must be test or live")
    return profile

def _parse(path):
    values, unknown = {}, []
    try: lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc: raise EnvFileError(f"cannot read credential file: {type(exc).__name__}") from exc
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if not line or line.startswith("#"): continue
        if "=" not in line: raise EnvFileError(f"invalid credential line {number}")
        key, value = (part.strip() for part in line.split("=", 1))
        if not _KEY.fullmatch(key): raise EnvFileError(f"invalid credential key on line {number}")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'": value = value[1:-1]
        if _supported_variable(key): values[key] = value
        elif key not in unknown: unknown.append(key)
    return values, unknown

def _ensure_private_dir():
    root = private_root(); root.mkdir(mode=0o700, parents=True, exist_ok=True); os.chmod(root, 0o700)
    if root.is_symlink() or stat.S_IMODE(root.stat().st_mode) != 0o700: raise EnvFileError("private credential directory must be a real 0700 directory")
    return root

def _secure_file(path):
    if path.exists() and (path.is_symlink() or stat.S_IMODE(path.stat().st_mode) != 0o600): raise EnvFileError(f"credential file is not a regular 0600 file: {path.name}")

def _write_env(path, values, overwrite=False):
    _ensure_private_dir(); _secure_file(path)
    if path.exists() and not overwrite:
        existing, _ = _parse(path); existing.update({k: v for k, v in values.items() if k not in existing}); values = existing
    tmp = path.with_name(path.name + ".tmp"); fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            for key in sorted(values): handle.write(f"{key}={values[key]}\n")
        os.replace(tmp, path); os.chmod(path, 0o600)
    finally:
        if tmp.exists(): tmp.unlink()

def _private_values(profile):
    path = _ensure_private_dir() / f"{_profile(profile)}.env"
    if not path.exists(): return {}, [], []
    _secure_file(path); values, unknown = _parse(path)
    return values, unknown, (["ignored unknown private variables"] if unknown else [])

def load(root, profile="test"):
    profile = _profile(profile); values, unknown, warnings = _private_values(profile)
    for key, value in os.environ.items():
        if _supported_variable(key): values.setdefault(key, value)
    workspace = root / ".env"
    if workspace.exists():
        mode = stat.S_IMODE(workspace.stat().st_mode)
        if mode & 0o077: warnings.append("workspace .env has insecure permissions")
        else:
            legacy, legacy_unknown = _parse(workspace)
            for key, value in legacy.items(): values.setdefault(key, value)
            unknown.extend(legacy_unknown)
    if profile == "test":
        for key, value in values.items():
            if _SECRET_NAME.search(key) and value.startswith(("sk_live_", "pk_live_", "rk_live_")): raise EnvFileError(f"live-mode credential cannot load in test profile: {key}")
    return values, unknown, warnings

def require(root, variable, profile="test"):
    values, _unknown, warnings = load(root, profile); value = values.get(variable)
    if not value: raise EnvFileError(warnings[0] if warnings else f"required credential {variable} is unavailable")
    if profile == "test" and value.startswith(("sk_live_", "pk_live_", "rk_live_")): raise EnvFileError("live-mode credential rejected by test profile")
    return value

def migrate(root, overwrite=False):
    workspace = root / ".env"
    if not workspace.exists(): raise EnvFileError("workspace .env not found")
    values, _unknown = _parse(workspace); buckets = {"test": {}, "live": {}}
    for key, value in values.items():
        if not _secret_variable(key): continue
        if value.startswith(("sk_test_", "pk_test_", "rk_test_")): buckets["test"][key] = value
        elif value.startswith(("sk_live_", "pk_live_", "rk_live_")): buckets["live"][key] = value
        else: raise EnvFileError(f"credential mode is not recognizable for {key}")
    root_dir = _ensure_private_dir()
    for profile, bucket in buckets.items():
        if bucket or (root_dir / f"{profile}.env").exists(): _write_env(root_dir / f"{profile}.env", bucket, overwrite=overwrite)
    print(f"migrated test={len(buckets['test'])} live={len(buckets['live'])} credential entries")

def enroll(profile, variables):
    profile = _profile(profile); root = _ensure_private_dir(); path = root / f"{profile}.env"; current = {}
    if path.exists(): _secure_file(path); current, _ = _parse(path)
    additions = {}
    for variable in variables:
        if not _supported_variable(variable): raise EnvFileError(f"unsupported credential variable: {variable}")
        if current.get(variable): continue
        value = getpass.getpass(f"{profile} {variable}: ")
        if not value: raise EnvFileError(f"empty value refused for {variable}")
        if profile == "test" and value.startswith(("sk_live_", "pk_live_", "rk_live_")): raise EnvFileError("live-mode credential refused in test profile")
        additions[variable] = value
    _write_env(path, additions); print(f"enrolled {len(additions)} {profile} credential entries")

def _object_path(profile): return _ensure_private_dir() / f"objects-{_profile(profile)}.json"

def load_client_secret(experiment, resource_id, principal, profile="test"):
    path = _object_path(profile)
    if not path.exists(): raise EnvFileError("private client-secret store is unavailable")
    _secure_file(path)
    records = json.loads(path.read_text(encoding="utf-8"))
    for record in records:
        if (record.get("experiment"), record.get("resource_id"), record.get("principal")) == (experiment, resource_id, principal):
            value = record.get("client_secret")
            if not isinstance(value, str) or not _CLIENT_SECRET.fullmatch(value): raise EnvFileError("stored client-secret record is invalid")
            return value
    raise EnvFileError(f"no private client-secret association for {experiment}/{resource_id}/{principal}")

def record_client_secret(experiment, resource_id, principal, profile="test"):
    value = getpass.getpass(f"{profile} client secret for {resource_id}: ")
    if not _CLIENT_SECRET.fullmatch(value): raise EnvFileError("value does not match a PaymentIntent client-secret shape")
    path = _object_path(profile); _secure_file(path); records = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    records = [r for r in records if not (r.get("experiment") == experiment and r.get("resource_id") == resource_id)]
    records.append({"experiment": experiment, "resource_id": resource_id, "principal": principal, "client_secret": value})
    tmp = path.with_name(path.name + ".tmp"); fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle: json.dump(records, handle, indent=2, sort_keys=True); handle.write("\n")
        os.replace(tmp, path); os.chmod(path, 0o600)
    finally:
        if tmp.exists(): tmp.unlink()
    print(f"recorded client secret association for {experiment}/{resource_id}")

def print_status(root, profile="test"):
    values, _unknown, warnings = load(root, profile)
    keys=KNOWN_VARIABLES if PROGRAM_ID=="stripe" else tuple(sorted(values))
    for key in keys: print(f"{key}: {'loaded' if values.get(key) else 'missing'}")
    print(f"profile: {profile}")
    for warning in warnings: print(f"warning: {warning}", file=sys.stderr)

def main(argv=None):
    argv=list(sys.argv[1:] if argv is None else argv); program=None
    if "--program" in argv:
        index=argv.index("--program")
        if index+1>=len(argv): raise EnvFileError("--program requires an ID")
        program=argv[index+1]; del argv[index:index+2]
    try:
        program, workspace, _entry=program_context.resolve(program)
    except (ValueError,OSError,json.JSONDecodeError) as exc: raise EnvFileError(str(exc)) from exc
    global PROGRAM_ID
    PROGRAM_ID=program
    parser = argparse.ArgumentParser(prog="credentials"); sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("status"); p.add_argument("--profile", choices=("test", "live"), default="test")
    p = sub.add_parser("migrate"); p.add_argument("--overwrite", action="store_true")
    p = sub.add_parser("enroll"); p.add_argument("--profile", choices=("test", "live"), default="test"); p.add_argument("variables", nargs="+")
    p = sub.add_parser("record-client-secret"); p.add_argument("--profile", choices=("test", "live"), default="test"); p.add_argument("--experiment", required=True); p.add_argument("--resource", required=True); p.add_argument("--principal", required=True)
    args = parser.parse_args(argv); root = workspace
    if args.command == "status": print_status(root, args.profile)
    elif args.command == "migrate": migrate(root, args.overwrite)
    elif args.command == "enroll": enroll(args.profile, args.variables)
    elif args.command == "record-client-secret": record_client_secret(args.experiment, args.resource, args.principal, args.profile)

if __name__ == "__main__":
    try: main()
    except (EnvFileError, OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"credentials: {exc}", file=sys.stderr); raise SystemExit(2)
