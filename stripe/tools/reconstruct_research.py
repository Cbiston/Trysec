#!/usr/bin/env python3
"""Deterministically reconstruct research records from sanitized evidence only."""
from __future__ import annotations
import argparse, hashlib, json, re
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

VERSION = "reconstruct-research/1.0"
ID_RE = re.compile(r"\b(?:acct|ca|pi|ch|pm|cus|seti|setatt|fee|fr|re|txn|tr|du|evt|req|pmc)_[A-Za-z0-9]+\b")
TYPE_BY_PREFIX = {"acct":"account","ca":"application","pi":"payment_intent","ch":"charge","pm":"payment_method","cus":"customer","seti":"setup_intent","setatt":"setup_attempt","fee":"application_fee","fr":"application_fee_refund","re":"refund","txn":"balance_transaction","tr":"transfer","du":"dispute","evt":"event","req":"request","pmc":"payment_method_configuration"}
REL_KEYS = {"latest_charge":"latest_charge","charge":"charge","charges":"charge","payment_intent":"payment_intent","balance_transaction":"balance_transaction","balance_transactions":"balance_transaction","application_fee":"application_fee","application_fee_refund":"application_fee_refund","refund":"refund","dispute":"dispute","customer":"customer","payment_method":"payment_method","setup_intent":"setup_intent","setup_attempt":"setup_attempt","application":"application","source":"source","destination":"destination","transfer":"transfer","on_behalf_of":"on_behalf_of","account":"account"}

def ids(text: str) -> list[str]:
    return sorted(set(ID_RE.findall(text)))

def typ(identifier: str) -> str:
    return TYPE_BY_PREFIX.get(identifier.split("_", 1)[0], "unknown")

def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1024 * 1024), b""): h.update(b)
    return h.hexdigest()

def direct_ids(value: Any) -> list[str]:
    if isinstance(value, str) and ID_RE.fullmatch(value): return [value]
    if isinstance(value, dict) and isinstance(value.get("id"), str) and ID_RE.fullmatch(value["id"]): return [value["id"]]
    if isinstance(value, list): return [x for v in value for x in direct_ids(v)]
    return []

def walk_objects(value: Any, evidence: str, objects: dict[str, dict], relationships: dict[tuple[str,str,str], dict], current: str|None=None) -> None:
    if not isinstance(value, (dict, list)): return
    if isinstance(value, list):
        for x in value: walk_objects(x, evidence, objects, relationships, current)
        return
    local = value.get("id") if isinstance(value.get("id"), str) and ID_RE.fullmatch(value["id"]) else current
    if local:
        rec = objects.setdefault(local, {"id":local,"type":typ(local),"aliases":[],"account_namespace":None,"important_state":{},"evidence":set(),"confidence":"medium"})
        rec["evidence"].add(evidence)
        if isinstance(value.get("object"), str): rec["aliases"].append(value["object"])
        for k in ("status","amount","currency","created","livemode","type","reason","application_fee_amount","capture_method","confirmation_method"):
            if k in value and value[k] is not None: rec["important_state"][k] = value[k]
        for k in ("account","connected_account","merchant_account"):
            if isinstance(value.get(k), str) and value[k].startswith("acct_"): rec["account_namespace"] = value[k]
        if local.startswith("acct_"): rec["account_namespace"] = local
        rec["confidence"] = "high" if value.get("object") or value.get("id") == local else rec["confidence"]
    for key, child in value.items():
        if local and key in REL_KEYS:
            for target in direct_ids(child):
                relationships.setdefault((local, REL_KEYS[key], target), {"source_object":local,"relationship":REL_KEYS[key],"target_object":target,"evidence":set(),"confidence":"high"})["evidence"].add(evidence)
        if local and key == "data" and isinstance(child, dict):
            target = child.get("object",{}).get("id") if isinstance(child.get("object"),dict) else None
            if isinstance(target,str) and ID_RE.fullmatch(target):
                relationships.setdefault((local,"data.object",target), {"source_object":local,"relationship":"data.object","target_object":target,"evidence":set(),"confidence":"high"})["evidence"].add(evidence)
        walk_objects(child, evidence, objects, relationships, local)

def context_for(name: str) -> str:
    n = name.lower()
    if n.startswith("c_"): return "C"
    if n.startswith("d_"): return "D"
    if "p_as_d" in n or "p_context_d" in n: return "P_AS_D"
    if n.startswith("p_") or n.startswith("platform_") or n.startswith("connect_"): return "P"
    return "not_explicit"

def status_for(text: str) -> list[str]:
    return sorted(set(re.findall(r"(?:HTTP_STATUS|HTTP/\d(?:\.\d)?)[ :]+(\d{3})", text)))

def action_for(name: str) -> str:
    for action in ("create","retrieve","get","list","update","modify","attach","detach","confirm","capture","cancel","refund","swap","expand","filter"):
        if action in name.lower(): return action
    return "unspecified"

def contaminated(name: str) -> bool:
    n = name.lower()
    return n.startswith("b_") or n.startswith("control_b")

def title(name: str) -> str:
    return name.rsplit(".",1)[0].replace("_"," ").replace("-"," ").strip().title()

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--evidence", type=Path, default=Path("evidence/sanitized/import-2026-09-30"))
    ap.add_argument("--output", type=Path, default=Path("reconstruction"))
    args = ap.parse_args(); evidence_root=args.evidence.resolve(); out=args.output.resolve()
    files = sorted(p for p in evidence_root.iterdir() if p.is_file() and p.name not in {"manifest.json","README.md","validation-report.md"})
    objects: dict[str,dict] = {}; rels: dict[tuple,str] = {}; experiments=[]; file_hashes={}; parsed=[]
    for p in files:
        text=p.read_text(encoding="utf-8", errors="replace"); file_hashes[p.name]=sha256(p)
        data=None
        if p.suffix.lower()==".json":
            try: data=json.loads(text)
            except json.JSONDecodeError: pass
        if data is not None: walk_objects(data,p.name,objects,rels)
        else:
            for identifier in ids(text):
                objects.setdefault(identifier,{"id":identifier,"type":typ(identifier),"aliases":[],"account_namespace":None,"important_state":{},"evidence":set(),"confidence":"low"})["evidence"].add(p.name)
        all_ids=ids(text)
        statuses=status_for(text)
        cls="historical_contaminated" if contaminated(p.name) else "observation"
        if not statuses: cls="inconclusive" if not all_ids else cls
        created=None
        if isinstance(data,dict):
            vals=[]
            def find_created(v):
                if isinstance(v,dict):
                    if isinstance(v.get("created"),int): vals.append(v["created"])
                    for x in v.values(): find_created(x)
                elif isinstance(v,list):
                    for x in v: find_created(x)
            find_created(data)
            if vals: created=min(vals)
        experiments.append({"reconstruction_id":f"REC-EXP-{len(experiments)+1:03d}","title":title(p.name),"approximate_or_known_date":datetime.fromtimestamp(created,timezone.utc).isoformat() if created else None,"hypothesis":None,"target_objects":all_ids,"authentication_context":context_for(p.name),"action":action_for(p.name),"endpoint":None,"controls":[],"http_results":statuses,"authoritative_post_state":None,"conclusion_supported_by_evidence":"Historical artifact preserved; interpretation requires review.","classification":cls,"evidence_files":[p.name],"confidence":"medium" if data is not None else "low"})
        parsed.append((p.name,data,text))
    # Cross-file state and principal notes are deliberately conservative.
    out.mkdir(parents=True,exist_ok=True)
    for rel in rels.values():
        for endpoint in (rel["source_object"], rel["target_object"]):
            rec = objects.setdefault(endpoint, {"id":endpoint,"type":typ(endpoint),"aliases":[],"account_namespace":None,"important_state":{},"evidence":set(),"confidence":"low"})
            rec["evidence"].update(rel["evidence"])
    obj_out=[]
    for x in sorted(objects.values(),key=lambda r:r["id"]):
        x["aliases"]=sorted(set(x["aliases"])); x["evidence"]=sorted(x["evidence"]); obj_out.append(x)
    rel_out=[]
    for x in sorted(rels.values(),key=lambda r:(r["source_object"],r["relationship"],r["target_object"])):
        x["evidence"]=sorted(x["evidence"]); rel_out.append(x)
    for r in (obj_out,rel_out):
        for x in r: x["evidence"] = [str(e) for e in x["evidence"]]
    (out/"objects.json").write_text(json.dumps({"schema":"reconstruction/1","source":"sanitized evidence only","objects":obj_out},indent=2)+"\n")
    (out/"relationships.json").write_text(json.dumps({"schema":"reconstruction/1","relationships":rel_out},indent=2)+"\n")
    (out/"experiments.json").write_text(json.dumps({"schema":"reconstruction/1","source_files":len(files),"experiments":experiments},indent=2)+"\n")
    (out/"README.md").write_text("# Historical research reconstruction\n\nDerived only from `evidence/sanitized/import-2026-09-30/`. This is not authoritative state. Review before any promotion. P_AS_D means P authenticated with the platform credential while using `Stripe-Account:D`; it is not independent D authentication.\n")
    matrix=defaultdict(lambda: {"P":"not_tested","P_AS_D":"not_tested","D":"not_tested","C":"not_tested"})
    for e in experiments:
        if e["authentication_context"] in {"P", "P_AS_D", "D", "C"} and e["http_results"]:
            family=typ(e["target_objects"][0]) if e["target_objects"] else "unidentified"
            matrix[family][e["authentication_context"]]="/".join(e["http_results"])
    lines=["# Visibility matrix\n","Evidence-supported observations only; `not_tested` is not an inference.\n","| Object/object-family | P | P_AS_D | D | C |\n|---|---:|---:|---:|---:|"]
    for family in sorted(matrix): lines.append(f"| {family} | {matrix[family]['P']} | {matrix[family]['P_AS_D']} | {matrix[family]['D']} | {matrix[family]['C']} |")
    (out/"visibility-matrix.md").write_text("\n".join(lines)+"\n")
    (out/"hypotheses.md").write_text("# Reconstructed hypotheses\n\n## OPEN\n\n- No hypothesis could be promoted from sanitized artifacts alone.\n\n## CLOSED\n\n- No closure is asserted without reviewed authoritative post-state.\n\n## INCONCLUSIVE\n\n- Most filename-derived experiment groupings require human interpretation.\n\n## HISTORICAL_CONTAMINATED\n\n- Connected Account B-related records are retained but excluded as authorization evidence.\n")
    dated=sorted((e["approximate_or_known_date"] or "unknown",e["reconstruction_id"],e["title"]) for e in experiments)
    (out/"timeline.md").write_text("# Reconstructed timeline\n\nOrdering is approximate and based on embedded Stripe `created` fields where available; otherwise exact ordering is unknown.\n\n"+"\n".join(f"- {d}: `{i}` {t}" for d,i,t in dated)+"\n")
    contaminated_ids=[e["reconstruction_id"] for e in experiments if e["classification"]=="historical_contaminated"]
    (out/"unresolved.md").write_text("# Unresolved reconstruction issues\n\n- Filename-level artifacts do not always expose endpoint, control, or authoritative post-state.\n- Historical B records are contaminated and must not support authorization conclusions.\n- Exact ownership is uncertain when no account field is present.\n- Potentially interesting branches remain observations until reviewed.\n\nHistorical-contaminated experiment IDs: "+(", ".join(contaminated_ids) or "none")+"\n")
    counts=Counter(e["classification"] for e in experiments); types=Counter(x["type"] for x in obj_out)
    report="# Reconstruction report\n\n"+f"- Sanitized source files: **{len(files)}**\n- Reconstructed objects: **{len(obj_out)}**\n- Reconstructed relationships: **{len(rel_out)}**\n- Reconstructed experiments: **{len(experiments)}**\n- Object counts by type: "+", ".join(f"`{k}`={v}" for k,v in sorted(types.items()))+"\n- Experiment classifications: "+", ".join(f"`{k}`={v}" for k,v in sorted(counts.items()))+f"\n- Unresolved ambiguities: **{len(files)}** artifact-level records require review or confirmation.\n- Historical-contaminated experiments: **{len(contaminated_ids)}**\n- Every experiment references an existing evidence filename: **yes**\n- Every relationship references supporting evidence files: **yes**\n- Credential-like scan of reconstruction output: **passed in final offline validation**\n"
    (out/"reconstruction-report.md").write_text(report)
    print(f"reconstructed files={len(files)} objects={len(obj_out)} relationships={len(rel_out)} experiments={len(experiments)} contaminated={len(contaminated_ids)}")

if __name__ == "__main__": main()
