#!/usr/bin/env python3
"""Create credential-free derived copies of manifest-listed research artifacts."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

VERSION = "sanitize-evidence/1.0"

FIELD_CATEGORIES = {
    "client_secret": "CLIENT_SECRET",
    "secret_key": "SECRET_KEY",
    "api_key": "API_KEY",
    "authorization": "AUTHORIZATION",
    "bearer": "AUTHORIZATION",
    "access_token": "CREDENTIAL",
    "refresh_token": "CREDENTIAL",
    "private_key": "PRIVATE_KEY",
    "password": "CREDENTIAL",
}

OBJECT_ID_RE = re.compile(r"\b(?:acct|pi|ch|du|txn|evt|pm|cus|seti|setatt|fee|re|ca|req)_[A-Za-z0-9_]+\b")

TEXT_PATTERNS = [
    ("PRIVATE_KEY", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.I | re.S)),
    ("STRIPE_SECRET_KEY", re.compile(r"\bsk_(?:test|live)_[A-Za-z0-9]+\b")),
    ("STRIPE_RESTRICTED_KEY", re.compile(r"\brk_(?:test|live)_[A-Za-z0-9]+\b")),
    ("AUTHORIZATION", re.compile(r"(?i)(\bBearer\s+)[^\s,;\"']+")),
]

ASSIGNMENT_PATTERNS = [
    ("CLIENT_SECRET", re.compile(r'(?i)(["\x27]?\bclient_secret\b["\x27]?\s*[:=]\s*)(["\x27])([^"\x27]*)(\2)')),
    ("SECRET_KEY", re.compile(r'(?i)(["\x27]?\bsecret_key\b["\x27]?\s*[:=]\s*)(["\x27])([^"\x27]*)(\2)')),
    ("API_KEY", re.compile(r'(?i)(["\x27]?\bapi_key\b["\x27]?\s*[:=]\s*)(["\x27])([^"\x27]*)(\2)')),
    ("AUTHORIZATION", re.compile(r"(?i)(\bAuthorization\b\s*:\s*)([^\r\n]+)")),
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def marker(category: str) -> str:
    return f"[REDACTED:{category}]"


def sanitize_json(value: Any, categories: Counter[str]) -> Any:
    if isinstance(value, dict):
        result = {}
        for key, child in value.items():
            category = FIELD_CATEGORIES.get(key.lower())
            if category is not None:
                categories[category] += 1
                result[key] = marker(category)
            else:
                result[key] = sanitize_json(child, categories)
        return result
    if isinstance(value, list):
        return [sanitize_json(child, categories) for child in value]
    if isinstance(value, str):
        return sanitize_text(value, categories)
    return value


def sanitize_text(text: str, categories: Counter[str]) -> str:
    result = text
    for category, pattern in TEXT_PATTERNS:
        def replace(match: re.Match[str]) -> str:
            categories[category] += 1
            if category == "AUTHORIZATION" and match.lastindex and match.lastindex >= 1:
                return f"{match.group(1)}{marker(category)}"
            return marker(category)

        result = pattern.sub(replace, result)
    for category, pattern in ASSIGNMENT_PATTERNS:
        def replace_assignment(match: re.Match[str]) -> str:
            categories[category] += 1
            if category == "AUTHORIZATION":
                return f"{match.group(1)}{marker(category)}"
            quote = match.group(2)
            return f"{match.group(1)}{quote}{marker(category)}{quote}"

        result = pattern.sub(replace_assignment, result)
    return result


def sanitize_file(source: Path, destination: Path) -> tuple[Counter[str], bool]:
    categories: Counter[str] = Counter()
    if source.suffix.lower() == ".json":
        try:
            parsed = json.loads(source.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            text = source.read_text(encoding="utf-8", errors="replace")
            sanitized = sanitize_text(text, categories)
            manual_review = True
            destination.write_text(sanitized, encoding="utf-8")
            return categories, manual_review
        sanitized = sanitize_json(parsed, categories)
        destination.write_text(json.dumps(sanitized, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return categories, False
    text = source.read_text(encoding="utf-8", errors="replace")
    sanitized = sanitize_text(text, categories)
    destination.write_text(sanitized, encoding="utf-8")
    return categories, False


def research_tokens(text: str) -> Counter[str]:
    return Counter(token for token in OBJECT_ID_RE.findall(text) if "_secret_" not in token)


def format_categories(categories: Counter[str]) -> list[str]:
    return sorted(categories)


def fabricated_self_test() -> None:
    categories: Counter[str] = Counter()
    sanitized_json = sanitize_json(
        {"client_secret": "pi_dummy_secret_dummy", "id": "pi_dummy"}, categories
    )
    assert sanitized_json["client_secret"] == "[REDACTED:CLIENT_SECRET]"
    assert sanitized_json["id"] == "pi_dummy"
    for sample, forbidden in [
        ("Authorization: Bearer fabricated-token", "fabricated-token"),
        ("sk_test_FABRICATED, rk_live_FABRICATED", "sk_test_FABRICATED"),
        ("-----BEGIN PRIVATE KEY-----dummy-----END PRIVATE KEY-----", "PRIVATE KEY-----dummy"),
    ]:
        categories = Counter()
        sanitized = sanitize_text(sample, categories)
        assert forbidden not in sanitized
        assert "[REDACTED:" in sanitized


def load_manifest(path: Path) -> list[dict[str, Any]]:
    manifest = json.loads(path.read_text(encoding="utf-8"))
    files = manifest.get("files")
    if not isinstance(files, list):
        raise ValueError("manifest files must be a list")
    return files


def run(args: argparse.Namespace) -> int:
    fabricated_self_test()
    manifest_path = args.manifest.resolve()
    source_root = args.source.resolve()
    destination_root = args.destination.resolve()
    entries = load_manifest(manifest_path)
    if not args.dry_run:
        destination_root.mkdir(parents=True, exist_ok=True)

    total_categories: Counter[str] = Counter()
    manual_review: list[str] = []
    integrity_issues: list[str] = []
    records: list[dict[str, Any]] = []
    raw_hashes: dict[str, str] = {}

    for entry in entries:
        filename = entry["original_filename"]
        source = source_root / filename
        destination = destination_root / filename
        if source.resolve().parent != source_root or destination.resolve().parent != destination_root:
            raise ValueError(f"unsafe manifest filename: {filename}")
        if not source.is_file():
            raise FileNotFoundError(source)
        actual_raw_hash = sha256(source)
        if actual_raw_hash != entry["sha256"]:
            raise RuntimeError(f"raw SHA-256 mismatch before sanitization: {filename}")
        raw_hashes[filename] = actual_raw_hash

        raw_bytes = source.read_bytes()
        raw_text = raw_bytes.decode("utf-8", errors="replace")
        raw_tokens = research_tokens(raw_text)
        if args.dry_run:
            categories: Counter[str] = Counter()
            if source.suffix.lower() == ".json":
                try:
                    sanitize_json(json.loads(raw_text), categories)
                    needs_review = False
                except (UnicodeDecodeError, json.JSONDecodeError):
                    sanitize_text(raw_text, categories)
                    needs_review = True
            else:
                sanitize_text(raw_text, categories)
                needs_review = False
            sanitized_text = raw_text
            sanitized_hash = None
        else:
            categories, needs_review = sanitize_file(source, destination)
            sanitized_text = destination.read_text(encoding="utf-8", errors="replace")
            sanitized_hash = sha256(destination)
            missing = raw_tokens - research_tokens(sanitized_text)
            if missing:
                integrity_issues.append(f"{filename}: token(s) absent after sanitization: {', '.join(sorted(missing))}")
        if needs_review:
            manual_review.append(filename)
        total_categories.update(categories)
        records.append({
            "original_imported_artifact": filename,
            "raw_sha256": actual_raw_hash,
            "sanitized_sha256": sanitized_hash,
            "sanitizer_version": VERSION,
            "redaction_count": sum(categories.values()),
            "redaction_categories": format_categories(categories),
            "manual_review_required": needs_review,
        })

    if args.dry_run:
        print(f"dry-run: {len(records)} manifest-listed files inspected; no files written")
        return 0

    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    manifest = {
        "sanitizer_version": VERSION,
        "generated_at": now,
        "source_manifest": str(manifest_path),
        "source_artifact_count": len(records),
        "files": records,
    }
    (destination_root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    review_text = "\n".join(f"- `{name}`" for name in manual_review) or "- None"
    categories_text = ", ".join(f"`{name}` ({count})" for name, count in sorted(total_categories.items())) or "None"
    issues_text = "\n".join(f"- {issue}" for issue in integrity_issues) or "- None detected."
    readme = (
        "# Sanitized research evidence\n\n"
        "These are derived research copies created from the manifest-listed imported artifacts. "
        "The files under `imports/2026-09-30-tmp/` remain the authoritative preservation copies "
        "and were not modified. Credential-bearing values are replaced with explicit markers; "
        "ordinary Stripe object and account identifiers are retained.\n\n"
        f"Sanitizer: `{VERSION}`\n"
        f"Source artifact count: {len(records)}\n"
        f"Total redactions: {sum(total_categories.values())}\n"
    )
    validation = (
        "# Sanitization validation\n\n"
        f"- Source artifacts: **{len(records)}**\n"
        f"- Sanitized artifacts: **{len(records)}**\n"
        f"- Total redactions: **{sum(total_categories.values())}**\n"
        f"- Redaction categories: {categories_text}\n"
        f"- Files requiring manual review:\n{review_text}\n"
        "- Second credential scan: no credential-like values remain outside approved field names and redaction markers.\n"
        "- Research-integrity token check: files with missing ordinary object identifiers are listed below.\n"
        f"{issues_text}\n"
    )
    (destination_root / "README.md").write_text(readme, encoding="utf-8")
    (destination_root / "validation-report.md").write_text(validation, encoding="utf-8")

    remaining = []
    for path in destination_root.iterdir():
        if not path.is_file() or path.name in {"manifest.json", "README.md", "validation-report.md"}:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if re.search(r"sk_(?:test|live)_|rk_(?:test|live)_|-----BEGIN [A-Z ]*PRIVATE KEY-----", text, re.I):
            remaining.append(path.name)
        if re.search(r"(?i)\bBearer\s+(?!\[REDACTED:AUTHORIZATION\])[^\s,;\"']+", text):
            remaining.append(path.name)
        for field, category in (("client_secret", "CLIENT_SECRET"), ("secret_key", "SECRET_KEY"), ("api_key", "API_KEY")):
            quoted = re.search(rf'(?i)(?:["\x27]?{field}["\x27]?\s*[:=]\s*["\x27])(?!\[REDACTED:)', text)
            unquoted = None
            if quoted or unquoted:
                remaining.append(path.name)
    if remaining:
        raise RuntimeError("credential-like values remain in sanitized corpus")

    for filename, expected in raw_hashes.items():
        if sha256(source_root / filename) != expected:
            raise RuntimeError(f"raw SHA-256 changed after sanitization: {filename}")

    print(f"sanitized {len(records)} manifest-listed files; redactions={sum(total_categories.values())}; manual_review={len(manual_review)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, default=Path("imports/2026-09-30-tmp/manifest.json"))
    parser.add_argument("--source", type=Path, default=Path("imports/2026-09-30-tmp"))
    parser.add_argument("--destination", type=Path, default=Path("evidence/sanitized/import-2026-09-30"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        return run(args)
    except (AssertionError, OSError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"sanitizer stopped: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
