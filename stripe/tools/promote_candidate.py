#!/usr/bin/env python3
"""Validate and promote candidate-state into state with a durable backup."""
from __future__ import annotations
import hashlib, json, os, shutil, time
from pathlib import Path

ROOT=Path(__file__).resolve().parent.parent
CAND=ROOT/"candidate-state"; STATE=ROOT/"state"; BACKUPS=ROOT/"backups"
EVID=ROOT/"evidence/sanitized/import-2026-09-30"
FILES=["objects.json","relationships.json","experiments.json","hypotheses.json","hypotheses.md","findings.md","visibility-matrix.md","research-log.md","current.json"]

def digest(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b)
    return h.hexdigest()

def validate(tree):
    evid={p.name for p in EVID.iterdir() if p.is_file() and p.name not in {"manifest.json","README.md","validation-report.md"}}
    objs=json.loads((tree/"objects.json").read_text())["objects"]; ids={x["id"] for x in objs}
    rels=json.loads((tree/"relationships.json").read_text())["relationships"]
    exps=json.loads((tree/"experiments.json").read_text())["experiments"]; expids={x["id"] for x in exps}
    hyps=json.loads((tree/"hypotheses.json").read_text())["hypotheses"]
    assert all(set(x["evidence_artifacts"])<=evid for x in exps)
    assert all(set(x["evidence"])<=evid and x["source_object"] in ids and x["target_object"] in ids for x in rels)
    assert all(set(x["experiment_ids"])<=expids for x in hyps)
    contaminated={x["id"] for x in exps if x["classification"]=="historical_contaminated"}
    assert all(x["status"]=="HISTORICAL_CONTAMINATED" or not set(x["experiment_ids"])&contaminated for x in hyps)
    if tree != CAND: assert (tree/"current.json").is_file()
    return len(objs),len(rels),len(exps),len(hyps)

def main():
    stamp=time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())
    backup=BACKUPS/f"state-pre-milestone-6-{stamp}"
    if backup.exists(): raise SystemExit(f"backup already exists: {backup}")
    counts=validate(CAND)
    BACKUPS.mkdir(exist_ok=True)
    shutil.copytree(STATE,backup)
    backup_hashes={str(p.relative_to(backup)):digest(p) for p in backup.rglob("*") if p.is_file()}
    (backup/"SHA256SUMS.json").write_text(json.dumps({"source":"state before milestone 6","files":backup_hashes},indent=2)+"\n")
    temp=ROOT/f".state-milestone-6-{os.getpid()}"
    if temp.exists(): raise SystemExit(f"temporary promotion path exists: {temp}")
    temp.mkdir()
    try:
        for name in FILES:
            if name == "current.json":
                (temp/name).write_text(json.dumps({"active_program":"stripe-connect-authorization","active_hypothesis":None,"active_experiment":None,"last_completed_branch":"dispute-event-namespace","next_action":"select next research hypothesis after workspace promotion","notes":"Durable workspace established after historical reconstruction."}, indent=2)+"\n")
            else:
                shutil.copy2(CAND/name,temp/name)
        counts_after=validate(temp)
        displaced=backup/"state-live-displaced"
        os.rename(STATE,displaced)
        try:
            os.rename(temp,STATE)
        except Exception:
            os.rename(displaced,STATE)
            raise
        (backup/"promotion.json").write_text(json.dumps({"promoted_at":stamp,"candidate_counts":counts,"authoritative_counts":counts_after},indent=2)+"\n")
        print(f"backup={backup}")
        print(f"promoted_counts={counts_after}")
    finally:
        if temp.exists(): shutil.rmtree(temp)

if __name__=="__main__": main()
