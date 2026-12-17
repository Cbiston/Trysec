#!/usr/bin/env python3
"""Build review-only candidate state from audited reconstruction inputs."""
from __future__ import annotations
import json, re
from collections import Counter
from pathlib import Path

ROOT=Path("reconstruction")
EVID=Path("evidence/sanitized/import-2026-09-30")
OUT=Path("candidate-state")
CONTAMINATED={"b_get_platform_pi.txt","control_b_after_refund.json","control_b_confirm.txt","control_b_create.json","control_b_d_refund_fee.txt","control_b_p_refund_fee.txt","control_b_refunds_d.txt","control_b_refunds_p_as_d.txt"}
CONTEXT_TEXT={"P_AS_D":"Platform P acting on behalf of D using Stripe-Account; not independent D authentication."}

def read(name): return json.loads((ROOT/name).read_text())
def evidence_files(): return {p.name for p in EVID.iterdir() if p.is_file() and p.name not in {"manifest.json","README.md","validation-report.md"}}

def infer_contexts(members, fallback):
    out=set(x for x in fallback if x != "not_explicit")
    for f in members:
        n=f.lower()
        if "p_as_d" in n or "p_context_d" in n: out.add("P_AS_D")
        elif n.startswith("p_") or n.startswith("platform_") or n.startswith("connect_") or re.search(r"_p(?:[_.-]|$)", n): out.add("P")
        if n.startswith("d_") or re.search(r"_d(?:[_.-]|$)", n): out.add("D")
        if n.startswith("c_") or re.search(r"_c(?:[_.-]|$)", n): out.add("C")
    return sorted(out)
def main():
    groups=read("grouping-proposal.json")["groups"]
    old_objects=read("objects.json")["objects"]
    old_rels=read("relationships.json")["relationships"]
    old_exps=read("experiments.json")["experiments"]
    old_by_file={e["evidence_files"][0]:e for e in old_exps}
    valid_evidence=evidence_files()
    OUT.mkdir(exist_ok=True)

    rel_by_obj={}
    for r in old_rels:
        rel_by_obj.setdefault(r["source_object"],[]).append(r)
    objects=[]
    for o in sorted(old_objects,key=lambda x:x["id"]):
        evidence=sorted(o["evidence"])
        objects.append({
            "id":o["id"],"type":o["type"],"aliases":o.get("aliases",[]),
            "namespace_or_account":o.get("account_namespace"),"important_state":o.get("important_state",{}),
            "relationships":sorted([{"relationship":r["relationship"],"target_object":r["target_object"],"evidence":r["evidence"],"confidence":r["confidence"]} for r in rel_by_obj.get(o["id"],[])],key=lambda x:(x["relationship"],x["target_object"])),
            "evidence":evidence,"confidence":o.get("confidence","low"),
            "contamination_status":"historical_contaminated" if set(evidence)&CONTAMINATED else "clean_or_unclassified"
        })
    (OUT/"objects.json").write_text(json.dumps({"schema":"candidate-state/1","status":"candidate_for_human_review","objects":objects},indent=2)+"\n")

    relationships=[]
    for r in old_rels:
        relationships.append({"source_object":r["source_object"],"relationship":r["relationship"],"target_object":r["target_object"],"evidence":r["evidence"],"confidence":r["confidence"],"contamination_status":"historical_contaminated" if set(r["evidence"])&CONTAMINATED else "clean_or_unclassified"})
    (OUT/"relationships.json").write_text(json.dumps({"schema":"candidate-state/1","relationships":relationships},indent=2)+"\n")

    experiments=[]
    group_by_id={g["proposed_experiment_id"]:g for g in groups}
    for g in groups:
        members=g["member_evidence_files"]; rows=[old_by_file[f] for f in members if f in old_by_file]
        contexts=infer_contexts(members, g.get("principals_tested",[]))
        statuses=sorted(set(s for r in rows for s in r["http_results"]))
        contaminated=bool(set(members)&CONTAMINATED)
        json_members=[f for f in members if f.endswith(".json")]
        actions=sorted(set(g.get("actions",[])))
        mutation=any(a in {"create","update","modify","attach","refund","capture","cancel","confirm","swap"} for a in actions)
        hypothesis=f"Determine the authorization and namespace behavior of the {g['title'].lower()} branch in the tested contexts."
        if contaminated: hypothesis="Historical B authorization evidence is contaminated and cannot support a clean authorization conclusion."
        conclusion="Observed behavior is preserved for review; no unauthorized security impact is established by this candidate state."
        post={"availability":"review_required","snapshot_files":json_members,"note":"Object snapshots are preserved as evidence; authoritative post-state was not independently promoted by this builder."} if mutation else None
        experiments.append({
            "id":g["proposed_experiment_id"],"title":g["title"],"branch":g["title"],"date_time":None,
            "hypothesis":hypothesis,"target_objects":g.get("target_objects",[]),"principals":contexts,
            "authentication_context_notes":CONTEXT_TEXT,"request_action":actions,"controls":g.get("controls",[]),
            "evidence_artifacts":members,"observed_http_statuses":statuses,
            "important_response_or_state_differences":"Status differences, where present, are retained as observations and are not treated as security impact.",
            "mutation":mutation,"authoritative_post_state":post,"conclusion":conclusion,
            "classification":"historical_contaminated" if contaminated else "observation",
            "confidence":g.get("confidence","low"),"contamination_status":"historical_contaminated" if contaminated else "clean_or_unclassified",
            "review_notes":"P_AS_D means platform P acting on behalf of D using Stripe-Account; never independent D authentication." if "P_AS_D" in contexts else ""
        })
    (OUT/"experiments.json").write_text(json.dumps({"schema":"candidate-state/1","logical_experiment_count":len(experiments),"experiments":experiments},indent=2)+"\n")

    (OUT/"README.md").write_text("""# Candidate authoritative research state

This directory is a review-only candidate derived from the audited reconstruction and sanitized evidence. It is not authoritative and has not been promoted into `state/`.

The candidate corrects the earlier one-artifact-per-experiment model by using reviewed logical groups. P_AS_D always means Platform P acting on behalf of D using `Stripe-Account`; it is not independent D authentication. Connected Account B records remain segregated as historically contaminated.
""")
    (OUT/"hypotheses.md").write_text("""# Candidate hypotheses

## OPEN

- Review logical experiment grouping and complete missing controls, endpoints, and authoritative post-states.

## PAUSED

- No paused hypotheses recorded.

## CLOSED

- No hypotheses are promoted to closed by this candidate builder. Secure observations require human review before closure.

## INCONCLUSIVE

- Whether any observed cross-principal difference represents unauthorized security impact remains unestablished.

## HISTORICAL_CONTAMINATED

- Connected Account B authorization hypotheses are invalidated as authorization evidence because the supposed B secret was identical to the platform credential.
""")
    (OUT/"findings.md").write_text("""# Candidate findings

## OBSERVATIONS

- The candidate preserves tested HTTP results and object-state differences by logical branch without upgrading them to security findings.
- The dispute-2 visibility matrix records P and C as 404, and P_AS_D and D as 200, for the tested dispute, dispute balance transaction, and event artifacts.

## ANOMALIES

Zero currently promoted. Behavioral differences alone are not sufficient.

## CANDIDATE FINDINGS

Zero currently promoted.

## CONFIRMED FINDINGS

Zero. No unauthorized security impact has been demonstrated in this candidate state.

## HISTORICAL INVALIDATED RESULTS

- All eight Connected Account B records are retained as `historical_contaminated` and excluded from clean authorization conclusions.
""")

    matrix="""# Candidate visibility matrix

Tested observations only. `not_tested` is not an inference. P_AS_D means Platform P acting on behalf of D using Stripe-Account, not independent D authentication.

| Object / action | P | P_AS_D | D | C | Experiment | Conclusion |
|---|---:|---:|---:|---:|---|---|
| dispute retrieval | 404 | 200 | 200 | 404 | LOG-017 | Observed namespace/visibility difference; no vulnerability conclusion. |
| dispute balance transaction retrieval | 404 | 200 | 200 | 404 | LOG-017 | Observed namespace/visibility difference; no vulnerability conclusion. |
| dispute event retrieval | 404 | 200 | 200 | 404 | LOG-017 | Observed namespace/visibility difference; no vulnerability conclusion. |
| payment_intent family | not_tested | 200 | not_tested | 404 | LOG-015 / LOG-004 | Tested results only; untested cells remain untested. |
| customer family | not_tested | not_tested | 200 | 404 | LOG-003 | Observed isolation behavior; no vulnerability conclusion. |
| payment_method family | not_tested | not_tested | 200 | 404 | LOG-004 | Observed isolation behavior; no vulnerability conclusion. |
| setup_intent family | 200 | not_tested | 200 | 404 | LOG-005 / LOG-009 | Observed tested access; no untested inference. |
"""
    (OUT/"visibility-matrix.md").write_text(matrix)
    (OUT/"research-log.md").write_text("""# Candidate research log

This chronological narrative is reconstructed from sanitized artifacts and reviewed groupings; exact dates are not promoted where unavailable.

1. Identity/authentication cleanup separated P, D, C, and delegated P_AS_D; historical B work was segregated as contaminated.
2. Namespace tests examined direct-charge PaymentIntents, post-payment Charges, BalanceTransactions, disputes, and Events.
3. Financial authority tests covered application fees, refunds, capture, cancellation, partial capture, and metadata/lifecycle mutations.
4. Customer and PaymentMethod isolation tests compared D objects with C access and D-side attachment/substitution paths.
5. SetupIntent and SetupAttempt tests examined independent and delegated access contexts.
6. Client-secret and publishable-key binding artifacts were retained as observations; credential values remain redacted.
7. Lifecycle tests covered confirmation, manual capture, cancellation, and PaymentMethod substitution.
8. Idempotency-key, post-payment graph, and dispute graph artifacts were grouped as logical branches.
9. The clean second dispute graph rooted at `du_1ULGGSHtfw3izPe4QFGC7rPg` records tested P, P_AS_D, D, and C visibility.

Contaminated historical B work is preserved separately and is not used as clean evidence.
""")
    class_counts=", ".join(f"{k}={v}" for k,v in sorted(Counter(x["classification"] for x in experiments).items()))
    (OUT/"promotion-report.md").write_text(f"""# Promotion report

## Current authoritative state

- `state/objects.json`: 0 registered objects.
- `state/hypotheses.md`: foundation placeholder; no promoted historical hypotheses.
- `state/findings.md`: foundation placeholder; no promoted findings.

## Candidate state

- Objects: {len(objects)}
- Relationships: {len(relationships)}
- Logical experiments: {len(experiments)}
- Classifications: {class_counts}\n- Open hypotheses: 1\n- Closed hypotheses: 0\n- Anomalies: 0\n- Candidate findings: 0\n- Confirmed findings: 0\n- Historical-contaminated experiments: {sum(x["classification"]=="historical_contaminated" for x in experiments)}\n\nPromotion would replace empty authoritative state with the reviewed candidate registry, evidence-backed relationships, and grouped logical experiments. It must not occur until a human reviews grouping, controls, post-state semantics, and the contaminated-history exclusion. This task does not promote anything.\n""")

    # Local validation; failures stop before claiming a candidate is ready.
    assert all(set(e["evidence_artifacts"]) <= valid_evidence for e in experiments)
    assert all(set(r["evidence"]) <= valid_evidence for r in relationships)
    assert all(r["source_object"] in {o["id"] for o in objects} and r["target_object"] in {o["id"] for o in objects} for r in relationships)
    print(f"candidate objects={len(objects)} relationships={len(relationships)} logical_experiments={len(experiments)} contaminated={sum(x['classification']=='historical_contaminated' for x in experiments)}")

if __name__=="__main__": main()
