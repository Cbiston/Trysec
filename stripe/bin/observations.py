"""Structured observations and derived hypothesis lineage for local research."""
from __future__ import annotations

import json
import os
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

OBSERVATION_SCHEMA = "research-observations/1"

def now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")

def atomic_write(path: Path, text: str):
    tmp = path.with_name(path.name + f".tmp-{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)

@contextmanager
def state_lock(root: Path):
    lock_path = root / "state" / ".research-state.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = lock_path.open("a+")
    try:
        import fcntl
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()

def _load(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else default

def load_observations(root: Path):
    return _load(root / "state" / "observations.json", {"schema": OBSERVATION_SCHEMA, "observations": []})

def _save_observations(root, document):
    atomic_write(root / "state" / "observations.json", json.dumps(document, indent=2) + "\n")

def _hypotheses(root):
    return json.loads((root / "state" / "hypotheses.json").read_text(encoding="utf-8"))["hypotheses"]

def _observation_map(root):
    return {item.get("id"): item for item in load_observations(root).get("observations", [])}

def _experiment(root, experiment_id):
    path = root / "experiments" / experiment_id / "experiment.json"
    if not path.is_file():
        raise ValueError(f"unknown experiment: {experiment_id}")
    return path.parent, json.loads(path.read_text(encoding="utf-8"))

def _find_request(root, experiment_path, evidence_id):
    if not re.fullmatch(r"REQ-\d+", evidence_id):
        raise ValueError(f"unsupported or unknown evidence reference: {evidence_id}")
    path = experiment_path / "requests" / (evidence_id + ".json")
    if not path.is_file():
        raise ValueError(f"evidence {evidence_id} does not belong to {experiment_path.name}")
    record = json.loads(path.read_text(encoding="utf-8"))
    response = record.get("response")
    raw = root / response["raw_artifact"] if isinstance(response, dict) and response.get("raw_artifact") else None
    if record.get("request_id") != evidence_id:
        raise ValueError(f"evidence record identity mismatch: {evidence_id}")
    if record.get("state") != "response_received" or record.get("response_missing") or raw is None or not raw.is_file():
        raise ValueError(f"evidence {evidence_id} has no committed response")
    return record

def _ancestor_links(root, hypothesis_id, _visited=None):
    """Return validated child-to-ancestor derivation links, cycle-safe."""
    hypotheses = {item.get("id"): item for item in _hypotheses(root)}
    observations = _observation_map(root)
    current = hypothesis_id
    visited = set() if _visited is None else set(_visited)
    links = []
    while True:
        if current in visited:
            raise ValueError(f"hypothesis derivation cycle detected at {current}")
        visited.add(current)
        child = hypotheses.get(current)
        if child is None:
            raise ValueError(f"unknown hypothesis in derivation chain: {current}")
        parent_id = child.get("parent_id")
        if not parent_id:
            return links
        if parent_id not in hypotheses:
            raise ValueError(f"unknown parent hypothesis in derivation chain: {parent_id}")
        observation_id = child.get("derived_from_observation")
        observation = observations.get(observation_id)
        if observation is None:
            raise ValueError(f"unknown derivation observation: {observation_id}")
        if observation.get("hypothesis_id") != parent_id:
            raise ValueError(f"derivation observation {observation_id} does not belong to parent {parent_id}")
        derived_experiment = child.get("derived_from_experiment")
        if observation.get("experiment_id") != derived_experiment:
            raise ValueError(f"derivation experiment mismatch for {hypothesis_id}: {derived_experiment}")
        _path, experiment = _experiment(root, derived_experiment)
        if experiment.get("hypothesis_id") != parent_id:
            inherited_links = _ancestor_links(root, parent_id, visited)
            if not any(link["experiment_id"] == derived_experiment for link in inherited_links):
                raise ValueError(f"derivation experiment {derived_experiment} is not accessible from parent {parent_id}")
        for evidence_id in observation.get("evidence_references", []):
            _find_request(root, _path, evidence_id)
        links.append({"child_hypothesis_id": current, "ancestor_hypothesis_id": parent_id,
                      "observation_id": observation_id, "experiment_id": derived_experiment})
        current = parent_id

def evidence_provenance(root, experiment_id, hypothesis_id, evidence_references):
    hypotheses = {item.get("id"): item for item in _hypotheses(root)}
    if hypothesis_id not in hypotheses:
        raise ValueError(f"unknown hypothesis: {hypothesis_id}")
    experiment_path, experiment = _experiment(root, experiment_id)
    references = list(dict.fromkeys(evidence_references))
    if not references:
        raise ValueError("at least one evidence reference is required")
    owner = experiment.get("hypothesis_id")
    if owner == hypothesis_id:
        kind = "direct"
        source_hypothesis = hypothesis_id
    else:
        links = _ancestor_links(root, hypothesis_id)
        inherited = next((link for link in links if link["experiment_id"] == experiment_id), None)
        if inherited is None:
            raise ValueError(f"experiment {experiment_id} belongs to {owner}, not {hypothesis_id}, and has no valid ancestor derivation")
        kind = "inherited"
        source_hypothesis = owner
    for evidence_id in references:
        _find_request(root, experiment_path, evidence_id)
    return experiment_path, experiment, references, [{"reference": evidence_id, "kind": kind,
        "experiment_id": experiment_id, "hypothesis_id": source_hypothesis} for evidence_id in references]

def validate_observation_provenance(root, experiment_id, hypothesis_id, evidence_references):
    """Backward-compatible validation result; provenance details are available separately."""
    experiment_path, experiment, references, _details = evidence_provenance(root, experiment_id, hypothesis_id, evidence_references)
    return experiment_path, experiment, references

def _observation_markdown(observation):
    evidence = ", ".join(observation["evidence_references"])
    children = ", ".join(observation.get("derived_hypothesis_ids", [])) or "none"
    return (f"### {observation['id']} — {observation['classification']}\n\n"
            f"- Experiment: {observation['experiment_id']}\n- Hypothesis: {observation['hypothesis_id']}\n"
            f"- Evidence: {evidence}\n- Summary: {observation['summary']}\n"
            f"- Interpretation: {observation['interpretation']}\n- Status: {observation['status']}\n"
            f"- Derived hypotheses: {children}\n\n")

def _save_observation_markdown(root, document):
    text = "# Observations\n\nObservations are structured, evidence-backed records. An interesting difference is not automatically a security vulnerability.\n\n"
    for status in ("OPEN", "CLOSED"):
        text += f"## {status}\n\n"
        items = [item for item in document["observations"] if item.get("status", "OPEN") == status]
        text += "".join(_observation_markdown(item) for item in items) or "None recorded.\n\n"
    atomic_write(root / "state" / "observations.md", text)

def create_observation(root, experiment_id, hypothesis_id, evidence_references, classification, summary, interpretation):
    with state_lock(root):
        experiment_path, _experiment_doc, evidence, provenance = evidence_provenance(root, experiment_id, hypothesis_id, evidence_references)
        direct = [item["reference"] for item in provenance if item["kind"] == "direct"]
        inherited = [item["reference"] for item in provenance if item["kind"] == "inherited"]
        document = load_observations(root)
        numbers = [int(m.group(1)) for item in document["observations"] if (m := re.fullmatch(r"OBS-(\d+)", item.get("id", "")))]
        observation = {"id": f"OBS-{max(numbers, default=0) + 1:03d}", "created_at": now(),
                       "experiment_id": experiment_path.name, "hypothesis_id": hypothesis_id,
                       "evidence_references": evidence, "direct_evidence_references": direct,
                       "inherited_evidence_references": inherited, "evidence_provenance": provenance,
                       "summary": summary, "interpretation": interpretation,
                       "classification": classification, "status": "OPEN", "derived_hypothesis_ids": []}
        document["observations"].append(observation)
        _save_observations(root, document); _save_observation_markdown(root, document)
        return observation

def _append_hypothesis_markdown(root, hypothesis):
    path = root / "state" / "hypotheses.md"; text = path.read_text(encoding="utf-8"); marker = "## OPEN\n\n"
    if marker not in text: raise ValueError("hypothesis markdown is missing the OPEN section")
    evidence = ", ".join(hypothesis["derived_from_evidence"])
    entry = (f"### {hypothesis['id']} — {hypothesis['branch']}\n\n- Question: {hypothesis['question']}\n"
             f"- Experiments: none\n- Conclusion: Open; no conclusion has been drawn.\n- Confidence: low\n"
             f"- Evidence: {evidence}\n\n")
    atomic_write(path, text.replace(marker, marker + entry, 1))

def branch_hypothesis(root, parent_id, observation_id, question):
    with state_lock(root):
        hypotheses_path = root / "state" / "hypotheses.json"; document = json.loads(hypotheses_path.read_text(encoding="utf-8"))
        parent = next((item for item in document["hypotheses"] if item.get("id") == parent_id), None)
        if parent is None: raise ValueError(f"unknown parent hypothesis: {parent_id}")
        observations = load_observations(root); observation = next((item for item in observations["observations"] if item.get("id") == observation_id), None)
        if observation is None: raise ValueError(f"unknown observation: {observation_id}")
        if observation.get("hypothesis_id") != parent_id: raise ValueError(f"observation {observation_id} does not belong to {parent_id}")
        for field in ("experiment_id", "evidence_references"):
            if field not in observation: raise ValueError(f"observation {observation_id} is missing provenance field: {field}")
        evidence_provenance(root, observation["experiment_id"], parent_id, observation["evidence_references"])
        used = {item.get("id") for item in document["hypotheses"]}; prefix = parent_id + "-"
        allocated = set(parent.get("allocated_child_suffixes", [])); candidate = 0
        while f"{prefix}{chr(ord('A') + candidate)}" in used or chr(ord("A") + candidate) in allocated:
            candidate += 1
            if candidate > 25: raise ValueError(f"no available child suffix for {parent_id}")
        child_id = f"{prefix}{chr(ord('A') + candidate)}"
        child = {"id": child_id, "parent_id": parent_id, "relationship": "derived_from_observation",
                 "derived_from_observation": observation_id, "derived_from_experiment": observation["experiment_id"],
                 "derived_from_evidence": list(observation["evidence_references"]), "question": question,
                 "branch": f"Derived from {parent_id}", "experiment_ids": [], "relevant_objects": [],
                 "expected_secure_behavior": None, "status": "OPEN", "confidence": "low", "evidence_references": [],
                 "scope_note": "Conclusion is limited to the named tested paths and must not be generalized to untested objects, actions, or contexts."}
        parent.setdefault("allocated_child_suffixes", []).append(chr(ord("A") + candidate))
        document["hypotheses"].append(child); atomic_write(hypotheses_path, json.dumps(document, indent=2) + "\n"); _append_hypothesis_markdown(root, child)
        observation.setdefault("derived_hypothesis_ids", []).append(child_id); _save_observations(root, observations); _save_observation_markdown(root, observations)
        return child

def _hypothesis_maps(root):
    hypotheses = _hypotheses(root)
    return {item.get("id"): item for item in hypotheses}, _observation_map(root)

def _child_hypotheses(root, parent_id, hypotheses, observations):
    children = []
    for child in hypotheses.values():
        if child.get("parent_id") != parent_id:
            continue
        _ancestor_links(root, child["id"])
        observation_id = child.get("derived_from_observation")
        observation = observations.get(observation_id)
        if observation is None:
            raise ValueError(f"unknown derivation observation: {observation_id}")
        if child["id"] not in observation.get("derived_hypothesis_ids", []):
            raise ValueError(f"observation {observation_id} does not reference derived hypothesis {child['id']}")
        children.append(child)
    return sorted(children, key=lambda item: item.get("id", ""))

def _hypothesis_experiment_groups(root, hypothesis, observations):
    direct = list(dict.fromkeys(hypothesis.get("experiment_ids", [])))
    for path in sorted((root / "experiments").glob("EXP-*/experiment.json")):
        experiment = json.loads(path.read_text(encoding="utf-8"))
        if experiment.get("hypothesis_id") == hypothesis.get("id") and experiment.get("id") not in direct:
            direct.append(experiment["id"])
    associated = [item.get("experiment_id") for item in observations.values() if item.get("hypothesis_id") == hypothesis.get("id")]
    inherited = []
    for experiment_id in associated:
        if experiment_id and experiment_id not in direct and experiment_id not in inherited:
            inherited.append(experiment_id)
    return [(experiment_id, "direct") for experiment_id in direct] + [(experiment_id, "inherited/ancestor") for experiment_id in inherited]

def _render_hypothesis_node(root, hypothesis_id, hypotheses, observations, indent="", include_header=True):
    hypothesis = hypotheses.get(hypothesis_id)
    if hypothesis is None:
        raise ValueError(f"unknown hypothesis: {hypothesis_id}")
    lines = []
    if include_header:
        lines.append(f"{indent}{hypothesis_id} [{hypothesis.get('status', 'OPEN')}]")
        lines.append(f"{indent}  question: {hypothesis.get('question', '')}")
    children = _child_hypotheses(root, hypothesis_id, hypotheses, observations)
    attached_children = set()
    for experiment_id, ownership in _hypothesis_experiment_groups(root, hypothesis, observations):
        _path, experiment = _experiment(root, experiment_id)
        lines.append(f"\n{indent}  {experiment_id} [{experiment.get('lifecycle', 'unknown').upper()}] ({ownership})")
        for observation in sorted((item for item in observations.values()
                                   if item.get("hypothesis_id") == hypothesis_id
                                   and item.get("experiment_id") == experiment_id), key=lambda item: item.get("id", "")):
            lines.append(f"{indent}    {observation['id']} [{observation.get('status', 'OPEN')}]\n{indent}      {observation.get('summary', '')}")
            for child in children:
                if child.get("derived_from_observation") == observation.get("id"):
                    attached_children.add(child["id"])
                    lines.extend(_render_hypothesis_node(root, child["id"], hypotheses, observations, indent + "      ", True))
    for child in children:
        if child["id"] not in attached_children:
            raise ValueError(f"derived hypothesis {child['id']} is not attached to a displayed observation")
    return lines

def tree(root, hypothesis_id):
    if not re.fullmatch(r"HYP-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*", hypothesis_id):
        raise ValueError(f"malformed hypothesis ID: {hypothesis_id}")
    hypotheses, observations = _hypothesis_maps(root)
    if hypothesis_id not in hypotheses:
        raise ValueError(f"unknown hypothesis: {hypothesis_id}")
    _ancestor_links(root, hypothesis_id)
    return "\n".join(_render_hypothesis_node(root, hypothesis_id, hypotheses, observations))

def show_hypothesis(root, hypothesis_id):
    if not re.fullmatch(r"HYP-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*", hypothesis_id):
        raise ValueError(f"malformed hypothesis ID: {hypothesis_id}")
    hypotheses, observations = _hypothesis_maps(root)
    hypothesis = hypotheses.get(hypothesis_id)
    if hypothesis is None:
        raise ValueError(f"unknown hypothesis: {hypothesis_id}")
    links = _ancestor_links(root, hypothesis_id)
    children = _child_hypotheses(root, hypothesis_id, hypotheses, observations)
    print(f"Hypothesis: {hypothesis_id}")
    for field, label in (("status", "Status"), ("question", "Question"), ("branch", "Branch"),
                         ("expected_secure_behavior", "Expected behavior"), ("confidence", "Confidence"),
                         ("conclusion", "Conclusion"), ("created_at", "Created"), ("resolved_at", "Resolved"),
                         ("updated_at", "Updated")):
        if field in hypothesis and hypothesis.get(field) is not None:
            print(f"{label}: {hypothesis[field]}")
    if hypothesis.get("parent_id"):
        print(f"Parent hypothesis: {hypothesis['parent_id']}")
        print(f"Derived from observation: {hypothesis.get('derived_from_observation')}")
        print(f"Derived from experiment: {hypothesis.get('derived_from_experiment')}")
    direct_experiments = [experiment_id for experiment_id, ownership in _hypothesis_experiment_groups(root, hypothesis, observations) if ownership == "direct"]
    print("Direct experiments: " + (", ".join(direct_experiments) or "none"))
    print("Direct evidence: " + (", ".join(hypothesis.get("evidence_references", [])) or "none"))
    inherited_experiments = []
    for link in links:
        if link["experiment_id"] not in direct_experiments and link["experiment_id"] not in inherited_experiments:
            inherited_experiments.append(link["experiment_id"])
    print("Inherited/ancestor experiments: " + (", ".join(inherited_experiments) or "none"))
    print("Inherited/ancestor evidence: " + (", ".join(hypothesis.get("derived_from_evidence", [])) or "none"))
    print("Direct observations: " + (", ".join(sorted(item["id"] for item in observations.values() if item.get("hypothesis_id") == hypothesis_id)) or "none"))
    print("Child hypotheses: " + (", ".join(item["id"] for item in children) or "none"))
    print("Provenance chain:")
    chain = []
    for link in reversed(links):
        chain.extend([link["ancestor_hypothesis_id"], link["experiment_id"], link["observation_id"]])
    chain.append(hypothesis_id)
    print("  " + "\n  -> ".join(dict.fromkeys(chain)))
