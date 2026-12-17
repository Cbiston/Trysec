"""Resolve isolated Trysec program workspaces."""
from __future__ import annotations
import json, re
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[1]
REGISTRY = CODE_ROOT / "config" / "programs.json"
ID_RE = re.compile(r"^[a-z][a-z0-9-]{0,47}$")

def resolve(program: str | None = None):
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    selected = program or registry.get("default")
    if not isinstance(selected, str) or not ID_RE.fullmatch(selected):
        raise ValueError("invalid program ID")
    entry = registry.get("programs", {}).get(selected)
    if not isinstance(entry, dict):
        raise ValueError(f"unknown program: {selected}")
    root = (CODE_ROOT / entry["workspace"]).resolve()
    if root != CODE_ROOT and CODE_ROOT not in root.parents:
        raise ValueError("program workspace must remain inside the Trysec repository")
    return selected, root, entry

def initialize(root: Path, program: str, entry: dict):
    """Create an empty private runtime layout; never replace existing files."""
    for name in ("state", "experiments", "evidence/raw", "evidence/sanitized", "notes"):
        (root / name).mkdir(parents=True, exist_ok=True)
    state = root / "state"
    defaults = {
        "objects.json": {"objects": []}, "relationships.json": {"relationships": []},
        "experiments.json": {"experiments": []}, "hypotheses.json": {"hypotheses": []},
        "observations.json": {"observations": []}, "leads.json": {"schema": "trysec-leads/1", "leads": []},
        "current.json": {"active_program": program, "active_experiment": None, "active_hypothesis": None, "next_action": "Define scope and research objective."},
        "findings.md": "# Research findings\n\n## OBSERVATIONS\n\n## ANOMALIES\n\n## CANDIDATE FINDINGS\n\n## CONFIRMED FINDINGS\n\n## HISTORICAL INVALIDATED RESULTS\n",
        "hypotheses.md": "# Candidate hypothesis lifecycle\n\n## OPEN\n\n## PAUSED\n\n## CLOSED\n\n## INCONCLUSIVE\n\n## HISTORICAL_CONTAMINATED\n",
        "visibility-matrix.md": "# Visibility matrix\n\nNo visibility observations recorded.\n",
    }
    for filename, value in defaults.items():
        path = state / filename
        if not path.exists():
            path.write_text(value if isinstance(value, str) else json.dumps(value, indent=2) + "\n", encoding="utf-8")
    (root / "config").mkdir(exist_ok=True)
    scope = root / "config" / "scope.json"
    if not scope.exists():
        scope.write_text(json.dumps({"program": program, "authorization_status": entry.get("authorization_status", "pending"), "in_scope": [], "out_of_scope": []}, indent=2) + "\n", encoding="utf-8")

