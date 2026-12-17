#!/usr/bin/env python3
"""Offline coverage and authorization-gap tracking for the research CLI."""
from __future__ import annotations

import argparse
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

STATUS = {"UNTESTED", "PARTIAL", "TESTED", "DEFERRED", "NOT_APPLICABLE"}
GAP_STATUS = {"OPEN", "CLOSED", "DEFERRED"}
PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}
DIMENSION_NAMES = ("operations", "principals", "mechanisms", "relationships")
IDENTIFIER = re.compile(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*\Z")


def now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def atomic_write(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + f".tmp-{os.getpid()}")
    with tmp.open("w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def atomic_json(path: Path, value: dict) -> None:
    atomic_write(path, json.dumps(value, indent=2) + "\n")


def schema(root: Path) -> dict:
    return json.loads((root / "config" / "coverage-schema.json").read_text(encoding="utf-8"))


def state_path(root: Path) -> Path:
    return root / "state" / "coverage.json"


def load_state(root: Path) -> dict:
    path = state_path(root)
    if not path.is_file():
        raise ValueError("coverage is not initialized; run 'research coverage init'")
    document = json.loads(path.read_text(encoding="utf-8"))
    if document.get("schema") != "research-coverage/1":
        raise ValueError("unsupported coverage state schema")
    return document


def save_state(root: Path, document: dict) -> None:
    state_path(root).parent.mkdir(parents=True, exist_ok=True)
    atomic_json(state_path(root), document)


def blank_target(target_id: str, title: str | None = None) -> dict:
    return {
        "id": target_id,
        "title": title or target_id.replace("_", " ").capitalize(),
        "status": "UNTESTED",
        "dimensions": {name: [] for name in DIMENSION_NAMES},
        "tested_paths": [],
        "untested_paths": [],
        "deferred_paths": [],
        "hypothesis_ids": [],
        "experiment_ids": [],
        "evidence_references": [],
        "gap_ids": [],
        "coverage_gaps": [],
    }


def blank_surface(definition: dict) -> dict:
    targets = [blank_target(target_id) for target_id in definition.get("targets", [])]
    return {
        "id": definition["id"],
        "title": definition["title"],
        "description": definition.get("description", ""),
        "status": "UNTESTED",
        "targets": targets,
        "hypothesis_ids": [],
        "experiment_ids": [],
        "evidence_references": [],
        "gap_ids": [],
        "created_at": now(),
        "updated_at": now(),
    }


def init_coverage(root: Path) -> dict:
    path = state_path(root)
    if path.exists():
        raise ValueError(f"coverage state already exists: {path}")
    document = {
        "schema": "research-coverage/1",
        "created_at": now(),
        "updated_at": now(),
        "surfaces": [blank_surface(definition) for definition in schema(root).get("surfaces", [])],
        "gaps": [],
    }
    save_state(root, document)
    return document


def find_surface(document: dict, surface_id: str) -> dict:
    for surface in document.get("surfaces", []):
        if surface.get("id") == surface_id:
            return surface
    raise ValueError(f"unknown coverage surface: {surface_id}")


def find_target(surface: dict, target_id: str) -> dict:
    for target in surface.get("targets", []):
        if target.get("id") == target_id:
            return target
    raise ValueError(f"unknown target {target_id} on surface {surface['id']}")


def find_gap(document: dict, gap_id: str) -> dict:
    for gap in document.get("gaps", []):
        if gap.get("id") == gap_id:
            return gap
    raise ValueError(f"unknown coverage gap: {gap_id}")


def next_gap_id(document: dict) -> str:
    numbers = [int(match.group(1)) for gap in document.get("gaps", [])
               if (match := re.fullmatch(r"GAP-(\d+)", gap.get("id", "")))]
    return f"GAP-{max(numbers, default=0) + 1:03d}"


def hypothesis_exists(root: Path, hypothesis_id: str) -> bool:
    path = root / "state" / "hypotheses.json"
    if not path.is_file():
        return False
    document = json.loads(path.read_text(encoding="utf-8"))
    return any(item.get("id") == hypothesis_id for item in document.get("hypotheses", []))


def experiment_record(root: Path, experiment_id: str) -> tuple[Path | None, dict | None]:
    live = root / "experiments" / experiment_id / "experiment.json"
    if live.is_file():
        return live, json.loads(live.read_text(encoding="utf-8"))
    historical = root / "state" / "experiments.json"
    if historical.is_file():
        document = json.loads(historical.read_text(encoding="utf-8"))
        for item in document.get("experiments", []):
            if item.get("id") == experiment_id:
                return None, item
    return None, None


def experiment_exists(root: Path, experiment_id: str) -> bool:
    return experiment_record(root, experiment_id)[1] is not None


def logical_evidence_references(reference: str) -> set[str]:
    """Return the canonical reference plus exact logical IDs derivable from it."""
    refs = {reference}
    name = Path(reference).name
    match = re.fullmatch(r"(REQ-\d+)(?:\.[A-Za-z0-9_-]+)+", name)
    if match:
        refs.add(match.group(1))
    match = re.fullmatch(r"(EXT-\d+)(?:\.[A-Za-z0-9_-]+)+", name)
    if match:
        refs.add(match.group(1))
    return refs


def add_evidence_reference(refs: set[str], reference: str | None) -> None:
    if reference:
        refs.update(logical_evidence_references(reference))


def experiment_evidence(root: Path, experiment_id: str) -> set[str]:
    path, experiment = experiment_record(root, experiment_id)
    if experiment is None:
        return set()
    refs: set[str] = set()
    for reference in experiment.get("evidence_records", []):
        add_evidence_reference(refs, reference)
    for reference in experiment.get("external_evidence_records", []):
        add_evidence_reference(refs, reference)
    if path is not None:
        for request_path in sorted((path.parent / "requests").glob("REQ-*.json")):
            record = json.loads(request_path.read_text(encoding="utf-8"))
            response = record.get("response") or {}
            if record.get("state") == "response_received" and not record.get("response_missing"):
                for key in ("raw_artifact", "derived_artifact"):
                    add_evidence_reference(refs, response.get(key))
        for manifest_ref in experiment.get("external_evidence_records", []):
            manifest_path = root / manifest_ref
            if manifest_path.is_file():
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                add_evidence_reference(refs, manifest.get("id"))
                add_evidence_reference(refs, manifest.get("raw_artifact"))
    return refs


def validate_references(root: Path, hypothesis_ids: list[str], experiment_ids: list[str], evidence: list[str]) -> None:
    for hypothesis_id in hypothesis_ids:
        if not hypothesis_exists(root, hypothesis_id):
            raise ValueError(f"unknown hypothesis reference: {hypothesis_id}")
    for experiment_id in experiment_ids:
        if not experiment_exists(root, experiment_id):
            raise ValueError(f"unknown experiment reference: {experiment_id}")
        _path, experiment = experiment_record(root, experiment_id)
        if experiment.get("hypothesis_id") and hypothesis_ids and experiment["hypothesis_id"] not in hypothesis_ids:
            raise ValueError(f"experiment {experiment_id} is not associated with the supplied hypothesis reference")
    if evidence and experiment_ids:
        available = set()
        for experiment_id in experiment_ids:
            available.update(experiment_evidence(root, experiment_id))
        missing = [item for item in evidence if item not in available]
        if missing:
            raise ValueError("evidence reference is not present on linked experiment(s): " + ", ".join(missing))


def extend_unique(target: list, values: list[str]) -> None:
    for value in values:
        if value and value not in target:
            target.append(value)


def validate_status_transition(old: str, new: str) -> None:
    if new not in STATUS:
        raise ValueError(f"invalid coverage status: {new}")
    allowed = {
        "UNTESTED": {"UNTESTED", "PARTIAL", "TESTED", "DEFERRED", "NOT_APPLICABLE"},
        "PARTIAL": {"PARTIAL", "TESTED", "DEFERRED", "UNTESTED"},
        "TESTED": {"TESTED", "PARTIAL", "DEFERRED"},
        "DEFERRED": {"DEFERRED", "UNTESTED", "PARTIAL"},
        "NOT_APPLICABLE": {"NOT_APPLICABLE", "UNTESTED"},
    }
    if new not in allowed.get(old, set()):
        raise ValueError(f"invalid coverage status transition: {old} -> {new}")


def derive_surface_status(surface: dict, gaps: list[dict]) -> str:
    """Derive a surface status from its declared targets and unresolved gaps.

    This intentionally derives only ``status``. Parent dimensions, evidence,
    hypothesis, experiment, and path claims remain explicitly maintained and
    are never widened from child records.
    """
    targets = surface.get("targets", [])
    if not targets:
        return surface.get("status", "UNTESTED")

    statuses = [target.get("status", "UNTESTED") for target in targets]
    if all(status == "NOT_APPLICABLE" for status in statuses):
        return "NOT_APPLICABLE"
    if all(status == "UNTESTED" for status in statuses):
        return "UNTESTED"

    surface_gaps = [gap for gap in gaps if gap.get("surface") == surface.get("id")]
    if any(gap.get("status") == "DEFERRED" for gap in surface_gaps) or "DEFERRED" in statuses:
        return "DEFERRED"
    if all(status == "TESTED" for status in statuses) and not any(gap.get("status") == "OPEN" for gap in surface_gaps):
        return "TESTED"
    return "PARTIAL"


def recalculate_surface_statuses(document: dict) -> bool:
    """Reconcile every parent surface status; return whether anything changed."""
    changed = False
    gaps = document.get("gaps", [])
    for surface in document.get("surfaces", []):
        derived = derive_surface_status(surface, gaps)
        if surface.get("status") != derived:
            surface["status"] = derived
            changed = True
    return changed


def update_coverage(root: Path, args: argparse.Namespace) -> dict:
    document = load_state(root)
    surface = find_surface(document, args.surface)
    target = find_target(surface, args.target) if args.target else surface
    if args.status:
        validate_status_transition(target.get("status", "UNTESTED"), args.status)
        target["status"] = args.status
    if args.status in {"TESTED", "PARTIAL"}:
        if not args.hypothesis and not target.get("hypothesis_ids"):
            raise ValueError("PARTIAL/TESTED target updates require a hypothesis reference")
        if not args.experiment and not target.get("experiment_ids"):
            raise ValueError("PARTIAL/TESTED target updates require an experiment reference")
    hypothesis_ids = args.hypothesis or []
    experiment_ids = args.experiment or []
    evidence = args.evidence or []
    validate_references(root, hypothesis_ids, experiment_ids, evidence)
    extend_unique(target.setdefault("hypothesis_ids", []), hypothesis_ids)
    extend_unique(target.setdefault("experiment_ids", []), experiment_ids)
    extend_unique(target.setdefault("evidence_references", []), evidence)
    allowed_dimensions = schema(root).get("dimensions", {})
    for dimension in DIMENSION_NAMES:
        values = getattr(args, dimension)
        invalid = [value for value in values if value != "N/A" and value not in allowed_dimensions.get(dimension, [])]
        if invalid:
            raise ValueError(f"invalid {dimension} value(s): {', '.join(invalid)}")
        extend_unique(target.setdefault("dimensions", {}).setdefault(dimension, []), values)
    extend_unique(target.setdefault("tested_paths", []), args.tested_path or [])
    extend_unique(target.setdefault("untested_paths", []), args.untested_path or [])
    extend_unique(target.setdefault("deferred_paths", []), args.deferred_path or [])
    if target is not surface:
        extend_unique(surface.setdefault("hypothesis_ids", []), hypothesis_ids)
        extend_unique(surface.setdefault("experiment_ids", []), experiment_ids)
        extend_unique(surface.setdefault("evidence_references", []), evidence)
    surface["updated_at"] = now()
    document["updated_at"] = now()
    recalculate_surface_statuses(document)
    save_state(root, document)
    return target


def add_surface(root: Path, args: argparse.Namespace) -> dict:
    document = load_state(root)
    if any(item.get("id") == args.surface for item in document.get("surfaces", [])):
        raise ValueError(f"coverage surface already exists: {args.surface}")
    definitions = {item["id"]: item for item in schema(root).get("surfaces", [])}
    definition = definitions.get(args.surface)
    if definition is None:
        if not args.title or not args.description:
            raise ValueError("custom surfaces require --title and --description")
        definition = {"id": args.surface, "title": args.title, "description": args.description, "targets": []}
    elif args.title or args.description:
        definition = dict(definition)
        definition["title"] = args.title or definition["title"]
        definition["description"] = args.description or definition.get("description", "")
    surface = blank_surface(definition)
    document["surfaces"].append(surface)
    document["surfaces"].sort(key=lambda item: item["id"])
    document["updated_at"] = now()
    save_state(root, document)
    return surface


def add_target(root: Path, args: argparse.Namespace) -> dict:
    """Add one untested target with a single atomic state write."""
    document = load_state(root)
    surface = find_surface(document, args.surface)
    target_id = args.target_id
    if not IDENTIFIER.fullmatch(target_id):
        raise ValueError(f"invalid target identifier: {target_id}")
    if any(item.get("id") == target_id for item in surface.get("targets", [])):
        raise ValueError(f"target already exists on surface {args.surface}: {target_id}")
    if not args.title.strip():
        raise ValueError("target title must not be empty")

    target = blank_target(target_id, args.title)
    surface.setdefault("targets", []).append(target)
    # Parent status is derived by the existing generic aggregation only.
    recalculate_surface_statuses(document)
    timestamp = now()
    surface["updated_at"] = timestamp
    document["updated_at"] = timestamp
    save_state(root, document)
    return target


REMOVABLE_TARGET_FIELDS = {
    "id", "title", "status", "dimensions", "tested_paths", "untested_paths",
    "deferred_paths", "hypothesis_ids", "experiment_ids", "evidence_references",
    "gap_ids", "coverage_gaps",
}


def remove_target(root: Path, args: argparse.Namespace) -> dict:
    """Remove only an untested target with no linked or recorded research state."""
    document = load_state(root)
    surface = find_surface(document, args.surface)
    target = find_target(surface, args.target_id)

    if target.get("status", "UNTESTED") != "UNTESTED":
        raise ValueError(f"target cannot be removed: {args.target_id} has status {target.get('status')}")
    unexpected = sorted(set(target) - REMOVABLE_TARGET_FIELDS)
    if unexpected:
        raise ValueError(
            f"target cannot be removed: {args.target_id} has unsupported state field(s): {', '.join(unexpected)}"
        )
    for field in sorted(REMOVABLE_TARGET_FIELDS - {"id", "title", "status"}):
        value = target.get(field, {})
        non_empty = any(value.values()) if field == "dimensions" and isinstance(value, dict) else bool(value)
        if non_empty:
            raise ValueError(f"target cannot be removed: {args.target_id} has non-empty {field}")

    surface["targets"] = [item for item in surface.get("targets", []) if item is not target]
    surface["status"] = derive_surface_status(surface, document.get("gaps", []))
    timestamp = now()
    surface["updated_at"] = timestamp
    document["updated_at"] = timestamp
    save_state(root, document)
    return target


def validate_gap_dimensions(root: Path, raw: str | None) -> dict:
    if not raw:
        return {}
    try:
        dimensions = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError("invalid --dimensions: expected a JSON object") from exc
    if not isinstance(dimensions, dict):
        raise ValueError("invalid --dimensions: expected a JSON object")
    allowed = schema(root).get("dimensions", {})
    unknown = sorted(set(dimensions) - set(allowed))
    if unknown:
        raise ValueError("invalid --dimensions: unknown dimension(s): " + ", ".join(unknown))
    for name, values in dimensions.items():
        if not isinstance(values, list):
            raise ValueError(f"invalid --dimensions: {name} must be an array")
        invalid = [value for value in values if value not in allowed[name]]
        if invalid:
            raise ValueError(f"invalid --dimensions: invalid value(s) for {name}: {', '.join(map(str, invalid))}")
    return dimensions


def create_gap(root: Path, args: argparse.Namespace) -> dict:
    document = load_state(root)
    surface = find_surface(document, args.surface)
    taxonomy_targets = surface.get("targets", [])
    target = None
    requested_target = getattr(args, "target", None)
    if taxonomy_targets and not requested_target:
        raise ValueError(f"coverage gaps on taxonomy surface {args.surface} require --target")
    if requested_target:
        target = find_target(surface, requested_target)
    hypotheses = args.hypothesis or []
    experiments = args.experiment or []
    evidence = args.evidence or []
    validate_references(root, hypotheses, experiments, evidence)
    if evidence and not experiments:
        raise ValueError("evidence references require an experiment reference")
    dimensions = validate_gap_dimensions(root, args.dimensions)
    gap = {
        "id": next_gap_id(document),
        "surface": args.surface,
        "target_id": target.get("id") if target else None,
        "title": args.title,
        "description": args.description,
        "status": "OPEN",
        "priority": args.priority,
        "dimensions": dimensions,
        "reason": args.reason,
        "prerequisites": args.prerequisite or [],
        "discovered_by": args.discovered_by,
        "related_hypotheses": hypotheses,
        "related_experiments": experiments,
        "evidence_references": evidence,
        "created_at": now(),
        "updated_at": now(),
    }
    document["gaps"].append(gap)
    extend_unique(surface.setdefault("gap_ids", []), [gap["id"]])
    if target is not None:
        extend_unique(target.setdefault("gap_ids", []), [gap["id"]])
    surface["updated_at"] = now()
    document["updated_at"] = now()
    recalculate_surface_statuses(document)
    save_state(root, document)
    return gap


def migrate_legacy_gap_target(root: Path) -> str:
    document = load_state(root)
    gap = find_gap(document, "GAP-001")
    if gap.get("surface") != "account_sessions":
        raise ValueError("GAP-001 migration refused: expected surface account_sessions")
    surface = find_surface(document, "account_sessions")
    target = find_target(surface, "account_session_component_lifecycle")
    existing = gap.get("target_id")
    if existing and existing != target["id"]:
        raise ValueError(f"GAP-001 migration refused: existing target_id is {existing}")
    changed = False
    if existing != target["id"]:
        gap["target_id"] = target["id"]
        changed = True
    if gap["id"] not in surface.setdefault("gap_ids", []):
        surface["gap_ids"].append(gap["id"]); changed = True
    if gap["id"] not in target.setdefault("gap_ids", []):
        target["gap_ids"].append(gap["id"]); changed = True
    if changed:
        # Preserve all gap timestamps and fields; only the structural linkage changes.
        atomic_json(state_path(root), document)
        return "migrated"
    return "already_migrated"


def close_gap(root: Path, args: argparse.Namespace, status: str) -> dict:
    document = load_state(root)
    gap = find_gap(document, args.gap)
    if gap.get("status") == "CLOSED":
        raise ValueError(f"coverage gap is already closed: {args.gap}")
    if not args.reason:
        raise ValueError("closing or deferring a gap requires --reason")
    hypotheses = args.hypothesis or []
    experiments = args.experiment or []
    evidence = args.evidence or []
    if status == "CLOSED" and (not hypotheses or not experiments):
        raise ValueError("closing a gap requires --hypothesis and --experiment")
    validate_references(root, hypotheses, experiments, evidence)
    if status == "CLOSED":
        for experiment_id in experiments:
            _path, experiment = experiment_record(root, experiment_id)
            if experiment.get("lifecycle") != "completed":
                raise ValueError(f"experiment {experiment_id} is not completed")
    if evidence and not experiments:
        raise ValueError("evidence references require an experiment reference")
    gap["status"] = status
    gap["reason"] = args.reason
    extend_unique(gap.setdefault("related_hypotheses", []), hypotheses)
    extend_unique(gap.setdefault("related_experiments", []), experiments)
    extend_unique(gap.setdefault("evidence_references", []), evidence)
    gap["updated_at"] = now()
    document["updated_at"] = now()
    recalculate_surface_statuses(document)
    save_state(root, document)
    return gap


def canonical_experiment_records(root: Path) -> list[dict]:
    """Merge canonical historical and live sources, preferring live metadata."""
    records: dict[str, dict] = {}
    historical = root / "state" / "experiments.json"
    if historical.is_file():
        document = json.loads(historical.read_text(encoding="utf-8"))
        for item in document.get("experiments", []):
            if item.get("id"):
                records[item["id"]] = {"record": item, "source": "reconstructed"}
    for path in sorted((root / "experiments").glob("EXP-*/experiment.json")):
        item = json.loads(path.read_text(encoding="utf-8"))
        if item.get("id"):
            records[item["id"]] = {"record": item, "source": "live"}
    return [records[experiment_id] for experiment_id in sorted(records)]


def coverage_locations(document: dict, experiment_id: str) -> list[str]:
    locations = []
    for surface in sorted(document.get("surfaces", []), key=lambda item: item.get("id", "")):
        surface_id = surface.get("id", "")
        if experiment_id in surface.get("experiment_ids", []):
            locations.append(surface_id)
        for target in sorted(surface.get("targets", []), key=lambda item: item.get("id", "")):
            if experiment_id in target.get("experiment_ids", []):
                locations.append(f"{surface_id}/{target.get('id')}")
        for gap in sorted(document.get("gaps", []), key=lambda item: item.get("id", "")):
            if gap.get("surface") == surface_id and experiment_id in gap.get("related_experiments", []):
                locations.append(f"{surface_id}/gap:{gap.get('id')}")
    return list(dict.fromkeys(locations))


def evidence_inventory(root: Path, experiment_id: str) -> tuple[int, list[str]]:
    references = experiment_evidence(root, experiment_id)
    logical = sorted(item for item in references if re.fullmatch(r"(?:REQ|EXT)-\d+", item))
    canonical = set()
    for reference in references:
        if reference in logical:
            continue
        derived = [item for item in logical_evidence_references(reference)
                    if re.fullmatch(r"(?:REQ|EXT)-\d+", item)]
        canonical.add(derived[0] if derived else reference)
    # Logical-only external IDs are evidence even when no local manifest is available.
    canonical.update(logical)
    return len(canonical), logical


def reconciliation_row(root: Path, item: dict, document: dict) -> dict:
    experiment = item["record"]
    locations = coverage_locations(document, experiment["id"])
    count, logical = evidence_inventory(root, experiment["id"])
    flags = []
    for key in ("contamination_status", "validity", "invalid_status"):
        if experiment.get(key) is not None:
            flags.append(f"{key}={experiment[key]}")
    for key in ("contamination_note", "invalid_note"):
        if experiment.get(key):
            flags.append(f"{key}={experiment[key]}")
    if experiment.get("review_notes"):
        flags.append("review_notes=present")
    return {
        "id": experiment["id"],
        "hypothesis_id": experiment.get("hypothesis_id") or experiment.get("hypothesis") or "-",
        "title": experiment.get("title") or experiment.get("branch") or "-",
        "lifecycle": experiment.get("lifecycle") or "unknown",
        "classification": experiment.get("classification") or "-",
        "represented": bool(locations),
        "coverage": locations,
        "evidence_count": count,
        "evidence_ids": logical,
        "has_conclusion": bool(experiment.get("conclusion") or experiment.get("observed_result")),
        "history_flags": flags,
        "source": item["source"],
    }


def print_reconciliation_row(row: dict) -> None:
    print(f"{row['id']} {row['title']}")
    print(f"  hypothesis: {row['hypothesis_id']}")
    print(f"  lifecycle: {row['lifecycle']}")
    print(f"  classification: {row['classification']}")
    print(f"  coverage: {', '.join(row['coverage']) if row['coverage'] else 'none'}")
    print(f"  evidence: {row['evidence_count']} ({', '.join(row['evidence_ids']) if row['evidence_ids'] else 'none'})")
    print(f"  conclusion: {'yes' if row['has_conclusion'] else 'no'}")
    if row["history_flags"]:
        print(f"  history: {'; '.join(row['history_flags'])}")


def reconcile(root: Path, only_unreconciled: bool = False, only_represented: bool = False,
              experiment_id: str | None = None) -> None:
    document = load_state(root)
    rows = [reconciliation_row(root, item, document) for item in canonical_experiment_records(root)]
    if experiment_id:
        rows = [row for row in rows if row["id"] == experiment_id]
        if not rows:
            raise ValueError(f"unknown experiment: {experiment_id}")
    if only_unreconciled and only_represented:
        raise ValueError("--unreconciled and --represented cannot be combined")
    if only_unreconciled:
        rows = [row for row in rows if not row["represented"]]
    elif only_represented:
        rows = [row for row in rows if row["represented"]]
    groups = [
        ("ALREADY REPRESENTED", [row for row in rows if row["represented"]]),
        ("UNRECONCILED COMPLETED EXPERIMENTS", [row for row in rows if not row["represented"] and row["lifecycle"] == "completed"]),
        ("INCOMPLETE / INTERRUPTED / OTHER", [row for row in rows if not row["represented"] and row["lifecycle"] != "completed"]),
    ]
    printed = False
    for heading, group in groups:
        if not group:
            continue
        if printed:
            print()
        print(heading)
        for row in group:
            print_reconciliation_row(row)
        printed = True
    if not printed:
        print("no matching experiments")


def _read_json_if_present(path: Path) -> dict:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _historical_hypotheses(root: Path) -> dict[str, list[dict]]:
    document = _read_json_if_present(root / "state" / "hypotheses.json")
    result: dict[str, list[dict]] = {}
    for hypothesis in document.get("hypotheses", []):
        detail = {"id": hypothesis.get("id", "-"), "confidence": hypothesis.get("confidence", "unknown"), "status": hypothesis.get("status", "unknown")}
        for experiment_id in hypothesis.get("experiment_ids", []):
            result.setdefault(experiment_id, []).append(detail)
    return result


def _historical_reconstruction(root: Path) -> list[dict]:
    grouping = _read_json_if_present(root / "reconstruction" / "grouping-proposal.json")
    branch_audit = _read_json_if_present(root / "reconstruction" / "branch-audit.json")
    reconstructed = _read_json_if_present(root / "reconstruction" / "experiments.json")
    logical_state = _read_json_if_present(root / "state" / "experiments.json")
    artifact_by_file: dict[str, list[dict]] = {}
    for artifact in reconstructed.get("experiments", []):
        for evidence_file in artifact.get("evidence_files", []):
            artifact_by_file.setdefault(evidence_file, []).append(artifact)
    branches_by_log: dict[str, list[dict]] = {}
    for branch in branch_audit.get("branches", []):
        for log_id in branch.get("logical_experiments", []):
            branches_by_log.setdefault(log_id, []).append(branch)
    state_by_id = {item.get("id"): item for item in logical_state.get("experiments", []) if item.get("id")}
    hypotheses_by_experiment = _historical_hypotheses(root)
    result = []
    for group in grouping.get("groups", []):
        log_id = group.get("proposed_experiment_id")
        if not log_id or not log_id.startswith("LOG-"):
            continue
        state = state_by_id.get(log_id, {})
        branches = branches_by_log.get(log_id, [])
        artifacts = []
        for evidence_file in group.get("member_evidence_files", []):
            matches = artifact_by_file.get(evidence_file, [])
            if matches:
                for artifact in matches:
                    artifacts.append({
                        "evidence_file": evidence_file,
                        "reconstruction_id": artifact.get("reconstruction_id", "-"),
                        "authentication_context": artifact.get("authentication_context", "not_explicit"),
                        "http_results": artifact.get("http_results", []),
                        "confidence": artifact.get("confidence"),
                        "account_context": artifact.get("account_context"),
                        "request_log_url": artifact.get("request_log_url"),
                    })
            else:
                artifacts.append({
                    "evidence_file": evidence_file,
                    "reconstruction_id": "-",
                    "authentication_context": "not_explicit",
                    "http_results": [],
                    "confidence": None,
                    "account_context": None,
                    "request_log_url": None,
                })
        unresolved = []
        for branch in branches:
            unresolved.extend(branch.get("unresolved_questions", []))
        classification = state.get("classification")
        if not classification:
            classifications = [branch.get("classification") for branch in branches if branch.get("classification")]
            classification = classifications[0] if classifications else "reconstructed"
        result.append({
            "id": log_id,
            "title": state.get("title") or group.get("title") or "-",
            "classification": classification,
            "grouping_confidence": group.get("confidence", "unknown"),
            "hypothesis_details": hypotheses_by_experiment.get(log_id, []),
            "hypothesis_ids": [item["id"] for item in hypotheses_by_experiment.get(log_id, [])],
            "branches": [branch.get("branch", "-") for branch in branches],
            "evidence_files": group.get("member_evidence_files", []),
            "artifacts": artifacts,
            "unresolved_questions": list(dict.fromkeys(unresolved)),
            "controls": group.get("controls", []),
            "authoritative_post_state": state.get("authoritative_post_state") or [branch.get("authoritative_post_state") for branch in branches if branch.get("authoritative_post_state")],
            "conclusion": state.get("conclusion") or state.get("conclusion_supported_by_evidence"),
            "confidence": state.get("confidence") or group.get("confidence"),
        })
    return result


def _historical_evidence_exists(root: Path, filename: str) -> bool:
    for directory in (root / "imports", root / "evidence" / "sanitized"):
        if directory.is_dir() and any(path.name == filename for path in directory.rglob("*")):
            return True
    return False


def _history_review_status(root: Path, record: dict) -> tuple[str, list[str], str]:
    reasons = []
    classification = str(record.get("classification") or "").lower()
    if "contaminated" in classification or any("contaminated" in str(item).lower() for item in record.get("branches", [])):
        return "CONTAMINATED", ["explicit contaminated classification or branch metadata"], "contaminated historical branch"
    if not record.get("evidence_files") or not any(_historical_evidence_exists(root, item) for item in record["evidence_files"]):
        reasons.append("preserved evidence files are absent")
        return "INSUFFICIENT", reasons, "insufficient preserved evidence"
    contexts = [artifact.get("authentication_context") for artifact in record.get("artifacts", [])]
    weak = [context for context in contexts if context in (None, "", "not_explicit", "unknown")]
    invalid = [context for context in contexts if context not in (None, "", "not_explicit", "unknown", "P", "D", "C", "U", "P_AS_D")]
    if weak:
        reasons.append("independent principal provenance is not explicit for one or more artifacts")
    if invalid:
        reasons.append("one or more artifact authentication contexts are unresolved")
    if record.get("unresolved_questions"):
        reasons.append("reconstruction branch retains unresolved questions")
    if not record.get("controls"):
        reasons.append("control evidence is not explicitly recorded")
    if not record.get("authoritative_post_state"):
        reasons.append("authoritative post-state is not explicitly recorded")
    if reasons:
        return "NEEDS_REVIEW", reasons, "evidence exists but provenance or experimental support remains unresolved"
    return "READY", ["evidence and explicit artifact provenance are available for bounded human review"], "bounded historical review appears supportable"


def _history_review_record(root: Path, record: dict, coverage_document: dict) -> dict:
    status, reasons, provenance = _history_review_status(root, record)
    artifacts = []
    for artifact in record.get("artifacts", []):
        item = dict(artifact)
        item["principal_provenance"] = (
            "P_AS_D is delegated platform context, not independent D authentication"
            if item.get("authentication_context") == "P_AS_D" else
            "explicit artifact context" if item.get("authentication_context") in {"P", "D", "C", "U"} else
            "not explicit; filename suffixes are not accepted as provenance"
        )
        item["corroborating_account_context"] = artifact.get("account_context") or artifact.get("request_log_url") or None
        artifacts.append(item)
    logical_ids = sorted({logical for evidence_file in record.get("evidence_files", [])
                          for logical in logical_evidence_references(evidence_file)
                          if re.fullmatch(r"(?:REQ|EXT)-\d+", logical)})
    return {
        **record,
        "evidence_logical_ids": logical_ids,
        "review_status": status,
        "review_reasons": reasons,
        "principal_provenance_assessment": provenance,
        "coverage": coverage_locations(coverage_document, record["id"]),
        "represented_in_coverage": bool(coverage_locations(coverage_document, record["id"])),
        "artifacts": artifacts,
    }


def _print_history_review(record: dict) -> None:
    print(f"{record['id']} {record['title']}")
    print("  warning: historical reconstruction is non-authoritative; human review is required")
    print(f"  classification: {record['classification']}")
    print(f"  grouping confidence: {record['grouping_confidence']}")
    hypotheses = ', '.join(f"{item['id']} (confidence={item['confidence']}, status={item['status']})" for item in record.get('hypothesis_details', []))
    print(f"  hypotheses: {hypotheses if hypotheses else 'none'}")
    print(f"  branches: {', '.join(record['branches']) if record['branches'] else 'none'}")
    print(f"  evidence files: {', '.join(record['evidence_files']) if record['evidence_files'] else 'none'}")
    print(f"  evidence logical IDs: {', '.join(record['evidence_logical_ids']) if record['evidence_logical_ids'] else 'none'}")
    for artifact in record["artifacts"]:
        statuses = ",".join(artifact["http_results"]) if artifact["http_results"] else "unknown"
        print(f"  artifact {artifact['reconstruction_id']} {artifact['evidence_file']}: authentication_context={artifact['authentication_context']}; http={statuses}; provenance={artifact['principal_provenance']}")
        if artifact.get("corroborating_account_context"):
            print(f"    corroborating account context: {artifact['corroborating_account_context']}")
    print(f"  unresolved questions: {'; '.join(record['unresolved_questions']) if record['unresolved_questions'] else 'none recorded'}")
    print(f"  principal provenance: {record['principal_provenance_assessment']}")
    print(f"  review status: {record['review_status']}")
    print(f"  reasons: {'; '.join(record['review_reasons'])}")
    print(f"  coverage: {', '.join(record['coverage']) if record['coverage'] else 'not explicitly represented'}")
    print(f"  conclusion: {'present' if record.get('conclusion') else 'missing'}")


def history_review(root: Path, status: str | None = None, log_id: str | None = None, show: bool = False) -> None:
    coverage_document = load_state(root)
    records = _historical_reconstruction(root)
    reviewed = [_history_review_record(root, record, coverage_document) for record in records]
    if log_id:
        reviewed = [record for record in reviewed if record["id"] == log_id]
        if not reviewed:
            raise ValueError(f"unknown reconstructed experiment: {log_id}")
    if status:
        reviewed = [record for record in reviewed if record["review_status"] == status]
    if show:
        _print_history_review(reviewed[0])
        return
    groups = [(name, [record for record in reviewed if record["review_status"] == name])
              for name in ("READY", "NEEDS_REVIEW", "CONTAMINATED", "INSUFFICIENT")]
    printed = False
    for name, group in groups:
        if not group:
            continue
        if printed:
            print()
        print(name)
        for record in group:
            _print_history_review(record)
        printed = True
    if not printed:
        print("no matching reconstructed experiments")


def history_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="research history")
    sub = parser.add_subparsers(dest="command", required=True)
    review = sub.add_parser("review")
    review.add_argument("log_id", nargs="?")
    review.add_argument("--status", choices=["READY", "NEEDS_REVIEW", "CONTAMINATED", "INSUFFICIENT"])
    show = sub.add_parser("show")
    show.add_argument("log_id")
    return parser


def history_main(root: Path, argv: list[str]) -> None:
    args = history_parser().parse_args(argv)
    try:
        if args.command == "review":
            history_review(root, args.status, args.log_id, False)
        else:
            history_review(root, None, args.log_id, True)
    except (ValueError, json.JSONDecodeError) as exc:
        raise SystemExit(str(exc)) from exc


def summary(root: Path) -> None:
    document = load_state(root)
    if recalculate_surface_statuses(document):
        document["updated_at"] = now()
        save_state(root, document)
    counts = {status: 0 for status in sorted(STATUS)}
    for surface in document.get("surfaces", []):
        counts[surface.get("status", "UNTESTED")] = counts.get(surface.get("status", "UNTESTED"), 0) + 1
    print("surfaces:", len(document.get("surfaces", [])))
    print("status counts:", json.dumps(counts, sort_keys=True))
    for status in ("TESTED", "PARTIAL", "UNTESTED", "DEFERRED", "NOT_APPLICABLE"):
        print(f"{status.lower()} surfaces:", ", ".join(item["id"] for item in document["surfaces"] if item.get("status") == status) or "none")
    open_gaps = sorted((gap for gap in document.get("gaps", []) if gap.get("status") == "OPEN"), key=lambda item: (PRIORITY_ORDER.get(item.get("priority"), 9), item["id"]))
    print("high-priority open gaps:", ", ".join(gap["id"] for gap in open_gaps if gap.get("priority") == "high") or "none")
    closed = sorted((gap for gap in document.get("gaps", []) if gap.get("status") == "CLOSED"), key=lambda item: item["id"])
    print("recently closed gaps:", ", ".join(gap["id"] for gap in closed[-5:]) or "none")


def list_gaps(root: Path) -> None:
    document = load_state(root)
    gaps = sorted(document.get("gaps", []), key=lambda item: (item.get("status") != "OPEN", PRIORITY_ORDER.get(item.get("priority"), 9), item["id"]))
    for gap in gaps:
        print(f"{gap['id']}\t{gap['status']}\t{gap['priority']}\t{gap['surface']}\t{gap['title']}")


def show_surface(root: Path, surface_id: str) -> None:
    document = load_state(root)
    if recalculate_surface_statuses(document):
        document["updated_at"] = now()
        save_state(root, document)
    surface = find_surface(document, surface_id)
    surface = dict(surface)
    surface["targets"] = [
        dict(target, coverage_gaps=[gap for gap in document.get("gaps", [])
                                    if gap.get("surface") == surface_id
                                    and gap.get("target_id") == target.get("id")])
        for target in surface.get("targets", [])
    ]
    surface["open_gaps"] = [gap for gap in document.get("gaps", []) if gap.get("surface") == surface_id and gap.get("status") == "OPEN"]
    surface["closed_gaps"] = [gap for gap in document.get("gaps", []) if gap.get("surface") == surface_id and gap.get("status") == "CLOSED"]
    surface["deferred_gaps"] = [gap for gap in document.get("gaps", []) if gap.get("surface") == surface_id and gap.get("status") == "DEFERRED"]
    print(json.dumps(surface, indent=2, sort_keys=True))


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="research coverage")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("init")
    sub.add_parser("summary")
    sub.add_parser("gaps")
    sub.add_parser("migrate-gaps")
    reconcile_parser = sub.add_parser("reconcile")
    reconcile_parser.add_argument("--unreconciled", action="store_true")
    reconcile_parser.add_argument("--represented", action="store_true")
    reconcile_parser.add_argument("--experiment")
    show = sub.add_parser("show")
    show.add_argument("surface")
    add = sub.add_parser("add-surface")
    add.add_argument("--surface", required=True)
    add.add_argument("--title")
    add.add_argument("--description")
    add_target_parser = sub.add_parser("add-target", help="add an untested target to an existing surface")
    add_target_parser.add_argument("surface")
    add_target_parser.add_argument("--id", dest="target_id", required=True, help="lowercase snake_case target identifier")
    add_target_parser.add_argument("--title", required=True)
    remove_target_parser = sub.add_parser("remove-target", help="remove an empty untested target")
    remove_target_parser.add_argument("surface")
    remove_target_parser.add_argument("--id", dest="target_id", required=True, help="target identifier")
    update = sub.add_parser("update")
    update.add_argument("surface")
    update.add_argument("--target")
    update.add_argument("--status", choices=sorted(STATUS))
    for name in DIMENSION_NAMES:
        update.add_argument(f"--{name[:-1] if name.endswith('s') else name}", dest=name, action="append", default=[])
    update.add_argument("--tested-path", action="append", default=[])
    update.add_argument("--untested-path", action="append", default=[])
    update.add_argument("--deferred-path", action="append", default=[])
    update.add_argument("--hypothesis", action="append", default=[])
    update.add_argument("--experiment", action="append", default=[])
    update.add_argument("--evidence", action="append", default=[])
    gap = sub.add_parser("gap")
    gapsub = gap.add_subparsers(dest="gap_command", required=True)
    create = gapsub.add_parser("create")
    create.add_argument("--surface", required=True)
    create.add_argument("--target")
    create.add_argument("--title", required=True)
    create.add_argument("--description", required=True)
    create.add_argument("--priority", choices=["high", "medium", "low"], default="medium")
    create.add_argument("--reason", required=True)
    create.add_argument("--dimensions")
    create.add_argument("--prerequisite", action="append", default=[])
    create.add_argument("--discovered-by", choices=["manual", "experiment", "hypothesis", "coverage-review"], default="manual")
    create.add_argument("--hypothesis", action="append", default=[])
    create.add_argument("--experiment", action="append", default=[])
    create.add_argument("--evidence", action="append", default=[])
    for name in ("close", "defer"):
        command = gapsub.add_parser(name)
        command.add_argument("gap")
        command.add_argument("--reason", required=True)
        command.add_argument("--hypothesis", action="append", default=[])
        command.add_argument("--experiment", action="append", default=[])
        command.add_argument("--evidence", action="append", default=[])
    return p


def main(root: Path, argv: list[str]) -> None:
    args = parser().parse_args(argv)
    try:
        if args.command == "init":
            init_coverage(root)
            print(state_path(root).relative_to(root))
        elif args.command == "summary":
            summary(root)
        elif args.command == "gaps":
            list_gaps(root)
        elif args.command == "migrate-gaps":
            print(migrate_legacy_gap_target(root))
        elif args.command == "reconcile":
            reconcile(root, args.unreconciled, args.represented, args.experiment)
        elif args.command == "show":
            show_surface(root, args.surface)
        elif args.command == "add-surface":
            print(add_surface(root, args)["id"])
        elif args.command == "add-target":
            print(add_target(root, args)["id"])
        elif args.command == "remove-target":
            print(remove_target(root, args)["id"])
        elif args.command == "update":
            print(update_coverage(root, args)["id"])
        elif args.command == "gap":
            if args.gap_command == "create":
                print(create_gap(root, args)["id"])
            else:
                print(close_gap(root, args, "CLOSED" if args.gap_command == "close" else "DEFERRED")["id"])
    except (ValueError, json.JSONDecodeError) as exc:
        raise SystemExit(str(exc)) from exc
