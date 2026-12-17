#!/usr/bin/env python3
"""Read-only local research CLI for authoritative state."""
import argparse, json, os, re, sys
from datetime import datetime, timezone
from pathlib import Path
from collections import Counter
import recorder
import credentials
import coverage_cli
import observations
import agent
import program_context

ROOT=Path(__file__).resolve().parent.parent; STATE=ROOT/"state"
PROGRAM_ID="stripe"
def read(n): return json.loads((STATE/n).read_text())
def data(): return read("objects.json"),read("relationships.json"),read("experiments.json"),read("hypotheses.json")
def findings(): return (STATE/"findings.md").read_text()
def object_rows(): return data()[0]["objects"]
def experiment_rows(): return data()[2]["experiments"]
def hypothesis_rows(): return data()[3]["hypotheses"]
def show_status():
    o,r,e,h=data(); f=findings();
    print(f"objects: {len(o['objects'])}\nrelationships: {len(r['relationships'])}\nexperiments: {len(e['experiments'])}")
    print("hypotheses:",dict(sorted(Counter(x['status'] for x in h['hypotheses']).items())))
    sections={k:0 for k in ["OBSERVATIONS","ANOMALIES","CANDIDATE FINDINGS","CONFIRMED FINDINGS","HISTORICAL INVALIDATED RESULTS"]}; current=None
    for line in f.splitlines():
        if line.startswith("## ") and line[3:] in sections: current=line[3:]
        elif current and line.startswith("- "): sections[current]+=1
    print("findings:", sections)
    print("contaminated historical groups:",sum(x['classification']=='historical_contaminated' for x in e['experiments']))
    print("current:", json.dumps(read("current.json"), sort_keys=True))
    pointer=read("current.json"); aid=pointer.get("active_experiment"); print("active hypothesis:",pointer.get("active_hypothesis")); print("active experiment:",aid)
    if aid and (ROOT/"experiments"/aid/"experiment.json").is_file():
        ed=json.loads((ROOT/"experiments"/aid/"experiment.json").read_text()); reqs=sorted((ROOT/"experiments"/aid/"requests").glob("REQ-*.json")); last=json.loads(reqs[-1].read_text()) if reqs else None; pending=[p.stem for p in reqs if json.loads(p.read_text()).get("state") in {"prepared","sent","interrupted"}]; print("lifecycle state:",ed.get("lifecycle")); print("last request:",last.get("request_id") if last else None); print("pending/interrupted requests:",pending)
    else: print("lifecycle state: none"); print("last request: none"); print("pending/interrupted requests: []")
    print("next action:",pointer.get("next_action"))
def show_objects():
    for x in object_rows(): print(f"{x['id']}\t{x['type']}\t{x.get('namespace_or_account') or 'unknown'}\t{x['confidence']}")
def show_object(q):
    rows=[x for x in object_rows() if x['id']==q or q in x.get('aliases',[])]
    if not rows: print('not found'); return
    x=rows[0]; print(json.dumps(x,indent=2)); print('related experiments:')
    for e in experiment_rows():
        if x['id'] in e['target_objects']: print(e['id'],e['title'])
def show_experiments():
    for x in experiment_rows(): print(f"{x['id']}\t{x['title']}\t{x['classification']}\t{x['confidence']}")
    for p in sorted((ROOT/"experiments").glob("EXP-*/experiment.json")):
        x=json.loads(p.read_text()); print(f"{x['id']}\t{x['title']}\t{x.get('classification','observation')}\tlocal")
def show_experiment(q):
    rows=[x for x in experiment_rows() if x["id"]==q]
    if rows: print(json.dumps(rows[0],indent=2)); return
    p=ROOT/"experiments"/q/"experiment.json"; print(p.read_text() if p.is_file() else json.dumps({"error":"not found"},indent=2))
def show_hypotheses():
    for status in ['OPEN','PAUSED','CLOSED','INCONCLUSIVE','HISTORICAL_CONTAMINATED']:
        print(f"[{status}]")
        for x in hypothesis_rows():
            if x['status']==status:
                parent = f"\tparent={x['parent_id']}" if x.get('parent_id') else "\troot"
                print(f"{x['id']}\t{x['branch']}{parent}\t{x['question']}")
def show_hypothesis(q):
    rows=[x for x in hypothesis_rows() if x['id']==q]; print(json.dumps(rows[0] if rows else {'error':'not found'},indent=2))
def search(q):
    q=q.lower()
    for kind,rows in [('object',object_rows()),('experiment',experiment_rows()),('hypothesis',hypothesis_rows())]:
        for x in rows:
            if q in json.dumps(x).lower(): print(kind,x.get('id'))
def show_credentials():
    credentials.print_status(ROOT)

def atomic_text(path, text):
    tmp=path.with_name(path.name+f".tmp-{os.getpid()}")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)

def next_hypothesis_id(hypotheses):
    numbers=[int(match.group(1)) for item in hypotheses
             if (match:=re.fullmatch(r"HYP-(\d+)", item.get("id", "")))]
    return f"HYP-{max(numbers, default=0)+1:03d}"

def create_hypothesis(root, question, branch, expected):
    state=root/"state"
    path=state/"hypotheses.json"
    document=json.loads(path.read_text(encoding="utf-8"))
    hypothesis={
        "id": next_hypothesis_id(document["hypotheses"]),
        "question": question,
        "branch": branch,
        "experiment_ids": [],
        "relevant_objects": [],
        "expected_secure_behavior": expected,
        "status": "OPEN",
        "confidence": "low",
        "evidence_references": [],
        "scope_note": "Conclusion is limited to the named tested paths and must not be generalized to untested objects, actions, or contexts.",
    }
    document["hypotheses"].append(hypothesis)
    tmp=path.with_name(path.name+f".tmp-{os.getpid()}")
    tmp.write_text(json.dumps(document, indent=2)+"\n", encoding="utf-8")
    tmp.replace(path)

    markdown=state/"hypotheses.md"
    text=markdown.read_text(encoding="utf-8")
    entry=(f"### {hypothesis['id']} — {branch}\n\n"
           f"- Question: {question}\n"
           f"- Experiments: none\n"
           f"- Conclusion: Open; no conclusion has been drawn.\n"
           f"- Confidence: low\n"
           f"- Evidence: none\n\n")
    marker="## OPEN\n\n"
    if marker not in text:
        raise RuntimeError("hypothesis markdown is missing the OPEN section")
    atomic_text(markdown, text.replace(marker, marker+entry, 1))

    log=root/"notes"/"research-log.md"
    timestamp=datetime.now(timezone.utc).date().isoformat()
    with log.open("a", encoding="utf-8") as handle:
        handle.write(f"\n- {timestamp}: Created {hypothesis['id']} via the research CLI; status OPEN.\n")
    return hypothesis

def create_hypothesis_command(args):
    hypothesis=create_hypothesis(ROOT, args.question, args.branch, args.expected)
    print(hypothesis["id"])

def _committed_request_records(exp_path):
    records=[]
    for request_path in sorted((exp_path/"requests").glob("REQ-*.json")):
        record=json.loads(request_path.read_text(encoding="utf-8"))
        if record.get("state")=="response_received" and not record.get("response_missing") and record.get("response"):
            records.append(record)
    return records

def derive_experiment_references(exp_path, experiment):
    targets=list(dict.fromkeys(experiment.get("target_objects", [])))
    evidence=list(dict.fromkeys(experiment.get("evidence_records", [])))
    token_pattern=re.compile(r"\b(?:acct|evt|du|ch|pi|pm|seti|re|txn|fee|cus|dp|bt|req)_[A-Za-z0-9]+\b")
    for record in _committed_request_records(exp_path):
        for token in token_pattern.findall(record.get("path", "")):
            if token not in targets: targets.append(token)
        response=record["response"]
        for key in ("raw_artifact", "derived_artifact"):
            artifact=response.get(key)
            if artifact and artifact not in evidence: evidence.append(artifact)
    root=exp_path.parents[1]
    for manifest_ref in experiment.get("external_evidence_records", []):
        manifest_path=(root/manifest_ref).resolve()
        if root not in manifest_path.parents or not manifest_path.is_file():
            raise ValueError(f"external evidence manifest is missing: {manifest_ref}")
        manifest=json.loads(manifest_path.read_text(encoding="utf-8"))
        raw_ref=manifest.get("raw_artifact")
        raw_path=(root/raw_ref).resolve() if raw_ref else None
        if raw_path is None or root not in raw_path.parents or not raw_path.is_file():
            raise ValueError(f"external evidence raw artifact is missing: {raw_ref}")
        if sha256_file(raw_path) != manifest.get("sha256"):
            raise ValueError(f"external evidence hash mismatch: {manifest_ref}")
        for artifact in (manifest_ref, raw_ref):
            if artifact and artifact not in evidence: evidence.append(artifact)
    return targets, evidence

def sha256_file(path):
    import hashlib
    digest=hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024*1024), b""): digest.update(chunk)
    return digest.hexdigest()

def hypothesis_markdown_entry(hypothesis):
    experiments=", ".join(hypothesis.get("experiment_ids", [])) or "none"
    evidence=", ".join(hypothesis.get("evidence_references", [])) or "none"
    conclusion=hypothesis.get("conclusion") or "Open; no conclusion has been drawn."
    return (f"### {hypothesis['id']} — {hypothesis['branch']}\n\n"
            f"- Question: {hypothesis['question']}\n"
            f"- Experiments: {experiments}\n"
            f"- Conclusion: {conclusion}\n"
            f"- Confidence: {hypothesis.get('confidence', 'low')}\n"
            f"- Evidence: {evidence}\n\n")

def update_hypothesis_markdown(root, hypothesis):
    path=root/"state"/"hypotheses.md"
    text=path.read_text(encoding="utf-8")
    block=re.compile(rf"^### {re.escape(hypothesis['id'])} — .*?\n\n(?=### |## |\Z)", re.MULTILINE|re.DOTALL)
    text, matches=block.subn("", text, count=1)
    if matches != 1: raise RuntimeError(f"hypothesis markdown entry not found: {hypothesis['id']}")
    marker=f"## {hypothesis['status']}\n\n"
    if marker not in text: raise RuntimeError(f"hypothesis markdown section not found: {hypothesis['status']}")
    atomic_text(path, text.replace(marker, marker+hypothesis_markdown_entry(hypothesis), 1))

def render_hypotheses_markdown(document):
    groups={status:[] for status in ["OPEN","PAUSED","CLOSED","INCONCLUSIVE","HISTORICAL_CONTAMINATED"]}
    for hypothesis in document["hypotheses"]:
        groups.setdefault(hypothesis.get("status","OPEN"), []).append(hypothesis)
    text="# Candidate hypothesis lifecycle\n\nThese scoped lifecycle records are derived from the 28 reviewed logical experiments. CLOSED means the tested question has a bounded conclusion; it does not mean a vulnerability was found. P_AS_D means Platform P acting on behalf of D using Stripe-Account, not independent D authentication.\n\n"
    for status in ["OPEN","PAUSED","CLOSED","INCONCLUSIVE","HISTORICAL_CONTAMINATED"]:
        text += f"## {status}\n\n"
        if not groups.get(status): text += "None recorded.\n\n"
        else: text += "".join(hypothesis_markdown_entry(item) for item in groups[status])
    return text

def migrate_live_associations(root):
    state=root/"state"; hypotheses_path=state/"hypotheses.json"
    document=json.loads(hypotheses_path.read_text(encoding="utf-8"))
    by_id={item["id"]:item for item in document["hypotheses"]}; added=[]
    for experiment_path in sorted((root/"experiments").glob("EXP-*/experiment.json")):
        experiment=json.loads(experiment_path.read_text(encoding="utf-8"))
        hypothesis_id=experiment.get("hypothesis_id")
        if not hypothesis_id: continue
        if hypothesis_id not in by_id:
            raise ValueError(f"experiment {experiment['id']} references unknown hypothesis {hypothesis_id}")
        ids=by_id[hypothesis_id].setdefault("experiment_ids", [])
        if experiment["id"] not in ids:
            ids.append(experiment["id"]); added.append((experiment["id"],hypothesis_id))
    if added:
        atomic_text(hypotheses_path, json.dumps(document, indent=2)+"\n")
        atomic_text(state/"hypotheses.md", render_hypotheses_markdown(document))
    return added

def resolve_hypothesis(root, hypothesis_id, experiment_id, status, confidence, conclusion):
    state=root/"state"
    hypotheses_path=state/"hypotheses.json"
    document=json.loads(hypotheses_path.read_text(encoding="utf-8"))
    hypothesis=next((item for item in document["hypotheses"] if item.get("id")==hypothesis_id), None)
    if hypothesis is None: raise ValueError(f"unknown hypothesis: {hypothesis_id}")
    experiment_path=root/"experiments"/experiment_id
    experiment_file=experiment_path/"experiment.json"
    if not experiment_file.is_file(): raise ValueError(f"unknown experiment: {experiment_id}")
    experiment=json.loads(experiment_file.read_text(encoding="utf-8"))
    if experiment.get("lifecycle") != "completed": raise ValueError(f"experiment {experiment_id} is not completed")
    if experiment.get("hypothesis_id") != hypothesis_id:
        raise ValueError(f"experiment {experiment_id} belongs to {experiment.get('hypothesis_id')}, not {hypothesis_id}")
    targets, evidence=derive_experiment_references(experiment_path, experiment)
    hypothesis["experiment_ids"]=list(dict.fromkeys(hypothesis.get("experiment_ids", [])+[experiment_id]))
    hypothesis["relevant_objects"]=list(dict.fromkeys(hypothesis.get("relevant_objects", [])+targets))
    hypothesis["evidence_references"]=list(dict.fromkeys(hypothesis.get("evidence_references", [])+evidence))
    hypothesis["status"]=status
    hypothesis["confidence"]=confidence
    hypothesis["conclusion"]=conclusion
    hypothesis["observed_result"]=conclusion
    tmp=hypotheses_path.with_name(hypotheses_path.name+f".tmp-{os.getpid()}")
    tmp.write_text(json.dumps(document, indent=2)+"\n", encoding="utf-8")
    tmp.replace(hypotheses_path)
    update_hypothesis_markdown(root, hypothesis)
    with (root/"notes"/"research-log.md").open("a", encoding="utf-8") as handle:
        handle.write(f"\n- {datetime.now(timezone.utc).date().isoformat()}: Associated {experiment_id} with {hypothesis_id}; status {status}.\n")
    return hypothesis

def resolve_hypothesis_command(args):
    try:
        hypothesis=resolve_hypothesis(ROOT, args.hypothesis, args.experiment, args.status, args.confidence, args.conclusion)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    print(hypothesis["id"])

def observation_command(args):
    try:
        item=observations.create_observation(ROOT, args.experiment, args.hypothesis, args.evidence, args.classification, args.summary, args.interpretation)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    print(item["id"])

def branch_command(args):
    try:
        item=observations.branch_hypothesis(ROOT, args.parent, args.observation, args.question)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    print(item["id"])

def leads_command(argv):
    p=argparse.ArgumentParser(prog="research lead"); sp=p.add_subparsers(dest="action",required=True)
    sp.add_parser("list")
    a=sp.add_parser("add"); a.add_argument("--title",required=True); a.add_argument("--asset",required=True); a.add_argument("--source",required=True); a.add_argument("--note",required=True); a.add_argument("--bug-class",action="append",required=True); a.add_argument("--observation",action="append",default=[]); a.add_argument("--evidence",action="append",default=[])
    a=sp.add_parser("update"); a.add_argument("lead"); a.add_argument("--status",choices=["new","researching","scope_pending","in_scope","excluded","hypothesis","experiment","closed"]); a.add_argument("--note"); a.add_argument("--append-observation",action="append",default=[]); a.add_argument("--append-evidence",action="append",default=[])
    args=p.parse_args(argv); path=STATE/"leads.json"
    if not path.exists(): path.write_text(json.dumps({"schema":"trysec-leads/1","leads":[]},indent=2)+"\n")
    doc=json.loads(path.read_text(encoding="utf-8"))
    if args.action=="list":
        for lead in doc["leads"]: print(f"{lead['id']}\t{lead['status']}\t{lead['title']}\t{lead['asset']}")
        return
    if args.action=="add":
        # Asset and source are identifiers/URLs; notes are sanitized summaries only.
        if any(k in args.note.lower() for k in ("authorization:","cookie:","bearer ","token=")):
            raise SystemExit("lead note appears to contain secret material; store evidence separately")
        nums=[int(m.group(1)) for x in doc["leads"] if (m:=re.fullmatch(r"LEAD-(\d+)",x.get("id","")))]
        item={"id":f"LEAD-{max(nums,default=0)+1:03d}","program":PROGRAM_ID,"title":args.title,"asset":args.asset,"source":args.source,"bug_classes":list(dict.fromkeys(args.bug_class)),"status":"new","scope_status":"pending","note":args.note,"observations":args.observation,"evidence_references":args.evidence}
        doc["leads"].append(item)
    else:
        item=next((x for x in doc["leads"] if x["id"]==args.lead),None)
        if item is None: raise SystemExit(f"unknown lead: {args.lead}")
        if args.status=="in_scope":
            from urllib.parse import urlparse
            asset=item.get("asset",""); host=urlparse(asset if "://" in asset else "//"+asset).hostname
            scope_path=ROOT/"config"/"scope.json"
            scope=json.loads(scope_path.read_text(encoding="utf-8")) if scope_path.exists() else {}
            allowed=scope.get("in_scope",[])
            matches=any(host==domain or (domain.startswith("*.") and host and host.endswith(domain[1:])) for domain in allowed if isinstance(domain,str))
            if not host or not matches: raise SystemExit(f"cannot mark in scope: {host or 'asset host unavailable'} is not listed in {scope_path}")
        if args.status: item["status"]=args.status
        if args.status in {"in_scope","excluded"}: item["scope_status"]=args.status
        if args.note: item["note"]=args.note
        item.setdefault("observations",[]).extend(args.append_observation)
        item.setdefault("evidence_references",[]).extend(args.append_evidence)
    tmp=path.with_name(path.name+f".tmp-{os.getpid()}"); tmp.write_text(json.dumps(doc,indent=2)+"\n",encoding="utf-8"); tmp.replace(path)
    if args.action=="add": print(item["id"])

def select_program(argv):
    global ROOT, STATE, PROGRAM_ID
    argv=list(argv); selected=None
    i=0
    while i<len(argv):
        if argv[i]=="--program":
            if i+1>=len(argv): raise SystemExit("--program requires an ID")
            if selected is not None: raise SystemExit("--program may be specified once")
            selected=argv[i+1]; del argv[i:i+2]
        else: i+=1
    try: PROGRAM_ID, ROOT, entry=program_context.resolve(selected)
    except (ValueError, OSError, json.JSONDecodeError) as exc: raise SystemExit(str(exc)) from exc
    program_context.initialize(ROOT,PROGRAM_ID,entry); STATE=ROOT/"state"
    recorder.ROOT=ROOT; recorder.STATE=STATE; recorder.EXPERIMENTS=ROOT/"experiments"; recorder.CONFIG=ROOT/"config"; recorder.ASSOCIATION_WAL=STATE/"association-wal"
    credentials.PROGRAM_ID=PROGRAM_ID
    coverage_cli.ROOT=ROOT
    observations.ROOT=ROOT
    agent.ROOT=ROOT; agent.POLICY=ROOT/"config/agent-policy.json"
    if PROGRAM_ID!="stripe":
        recorder.PRINCIPALS={}
    return argv,entry

def main():
    args,entry=select_program(sys.argv[1:]); sys.argv=[sys.argv[0],*args]
    if len(args)>0 and args[0]=="lead":
        leads_command(args[1:]); return
    if PROGRAM_ID!="stripe" and args and args[0] in {"request","post-state","recover","response","request-record","concurrent-reversal","cross-account-idempotency","agent"}:
        raise SystemExit(f"{PROGRAM_ID}: Stripe-specific API experiment adapter is not configured; use experiment records and external evidence import")
    if len(sys.argv) > 1 and sys.argv[1] == "agent":
        agent.main(sys.argv[2:])
        return
    if len(sys.argv) > 1 and sys.argv[1] == "history":
        coverage_cli.history_main(ROOT, sys.argv[2:])
        return
    if len(sys.argv) > 1 and sys.argv[1] == "coverage":
        coverage_cli.main(ROOT, sys.argv[2:])
        return
    if sys.argv[1:] == ["migrate-associations"]:
        print(json.dumps(migrate_live_associations(ROOT)))
        return
    if len(sys.argv) > 1 and (sys.argv[1] in {"request","post-state","recover","response","request-record","concurrent-reversal","cross-account-idempotency"} or (sys.argv[1] == "experiment" and len(sys.argv) > 2 and sys.argv[2] in {"start","plan","activate","pause","current","note","close","abort","evidence"})):
        recorder.main(sys.argv[1:])
        return
    if len(sys.argv) > 2 and sys.argv[1:3] == ["hypothesis", "create"]:
        p=argparse.ArgumentParser(prog="research hypothesis create")
        p.add_argument("--question", required=True)
        p.add_argument("--branch", required=True)
        p.add_argument("--expected", required=True)
        create_hypothesis_command(p.parse_args(sys.argv[3:]))
        return
    if len(sys.argv) > 2 and sys.argv[1:3] == ["hypothesis", "resolve"]:
        p=argparse.ArgumentParser(prog="research hypothesis resolve")
        p.add_argument("hypothesis")
        p.add_argument("--experiment", required=True)
        p.add_argument("--status", required=True, choices=["OPEN", "PAUSED", "CLOSED", "INCONCLUSIVE"])
        p.add_argument("--confidence", required=True, choices=["low", "medium", "high"])
        p.add_argument("--conclusion", required=True)
        resolve_hypothesis_command(p.parse_args(sys.argv[3:]))
        return
    if len(sys.argv) > 2 and sys.argv[1:3] == ["hypothesis", "branch"]:
        p=argparse.ArgumentParser(prog="research hypothesis branch")
        p.add_argument("parent"); p.add_argument("--observation", required=True); p.add_argument("--question", required=True)
        branch_command(p.parse_args(sys.argv[3:])); return
    if len(sys.argv) > 2 and sys.argv[1:3] == ["hypothesis", "tree"]:
        try: print(observations.tree(ROOT, sys.argv[3]))
        except ValueError as exc: raise SystemExit(str(exc)) from exc
        return
    if len(sys.argv) > 2 and sys.argv[1:3] == ["hypothesis", "show"]:
        try: observations.show_hypothesis(ROOT, sys.argv[3])
        except ValueError as exc: raise SystemExit(str(exc)) from exc
        return
    if len(sys.argv) > 2 and sys.argv[1:3] == ["observation", "create"]:
        p=argparse.ArgumentParser(prog="research observation create")
        p.add_argument("--experiment", required=True); p.add_argument("--hypothesis", required=True)
        p.add_argument("--evidence", action="append", required=True); p.add_argument("--classification", required=True)
        p.add_argument("--summary", required=True); p.add_argument("--interpretation", required=True)
        observation_command(p.parse_args(sys.argv[3:])); return
    if len(sys.argv) > 2 and sys.argv[1:3] == ["observation", "show"]:
        item=next((x for x in observations.load_observations(ROOT)["observations"] if x["id"]==sys.argv[3]), None)
        if item is None: raise SystemExit(f"unknown observation: {sys.argv[3]}")
        print(json.dumps(item, indent=2)); return
    if sys.argv[1:3] == ["observation", "list"]:
        for item in observations.load_observations(ROOT)["observations"]:
            print(f"{item['id']}\t{item['status']}\t{item['classification']}\t{item['summary']}")
        return
    p=argparse.ArgumentParser(prog='research'); p.add_argument('command',choices=['status','credentials','objects','object','experiments','experiment','hypotheses','hypothesis','visibility','findings','search','lead']); p.add_argument('query',nargs='?'); a=p.parse_args()
    if a.command=='status': show_status()
    elif a.command=='credentials': show_credentials()
    elif a.command=='objects': show_objects()
    elif a.command=='object' and a.query: show_object(a.query)
    elif a.command=='experiments': show_experiments()
    elif a.command=='experiment' and a.query: show_experiment(a.query)
    elif a.command=='hypotheses': show_hypotheses()
    elif a.command=='hypothesis' and a.query: show_hypothesis(a.query)
    elif a.command=='visibility': print((STATE/'visibility-matrix.md').read_text())
    elif a.command=='findings': print(findings())
    elif a.command=='search' and a.query: search(a.query)
    else: p.error('this command requires an ID or search text')
if __name__=='__main__': main()
