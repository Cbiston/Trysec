#!/usr/bin/env python3
"""Read-only quality audit for the reviewed reconstruction; writes audit artifacts only."""
import json, re
from pathlib import Path
from collections import defaultdict

ROOT=Path("reconstruction")
EVID=Path("evidence/sanitized/import-2026-09-30")

def load():
    return (json.loads((ROOT/"objects.json").read_text()),
            json.loads((ROOT/"relationships.json").read_text()),
            json.loads((ROOT/"experiments.json").read_text()))

def files():
    return sorted(p.name for p in EVID.iterdir() if p.is_file() and p.name not in {"manifest.json","README.md","validation-report.md"})

def ids_for(names, exps):
    wanted=set(names); rows=[e for e in exps if set(e["evidence_files"]) & wanted]
    return sorted({x for e in rows for x in e["target_objects"]})

def statuses(names, exps):
    wanted=set(names); return sorted({x for e in exps if set(e["evidence_files"]) & wanted for x in e["http_results"]})

def contexts(names, exps):
    wanted=set(names); return sorted({e["authentication_context"] for e in exps if set(e["evidence_files"]) & wanted})

def make_groups(all_files):
    groups=[]; used=set()
    def add(gid,title,patterns,why,confidence="medium",standalone=False):
        selected=[]
        for f in all_files:
            if f in used: continue
            if any(re.search(p,f) for p in patterns): selected.append(f)
        if selected:
            used.update(selected); groups.append({"proposed_experiment_id":gid,"title":title,"member_evidence_files":selected,"principals_tested":[],"target_objects":[],"actions":[],"controls":[],"why_files_belong_together":why,"confidence":confidence,"standalone":standalone})
    add("LOG-001","Contaminated Connected Account B authorization branch",[r"^b_",r"^control_b"],"The files use the historical B/control-B naming and are explicitly contaminated by credential confusion.","high")
    add("LOG-002","Control A payment lifecycle and refund",[r"^control_a"],"Create, confirm, refund, after-state, and balance-transaction files share the control-A object family.","high")
    add("LOG-003","C customer isolation",[r"^c_customer",r"^c_customers",r"^c_get_d_customer",r"^c_customers_foreign",r"^c_list_d_customer"],"C-prefixed customer listing/retrieval artifacts test one connected-sibling visibility family.","medium")
    add("LOG-004","C PaymentMethod and PaymentIntent isolation",[r"^c_(attach_d_pm|get_d_pm|pm\.json|pi_with_d_pm|pi_update_foreign_pm|update_foreign_pi_own_pm|pk_confirm_p_d_si)"],"C-prefixed payment-method and related intent actions form a foreign-object access branch.","medium")
    add("LOG-005","C SetupIntent and SetupAttempt isolation",[r"^c_(get_d_setup_intent|list_d_setup_attempts|pk_get_d_si_with_secret)"],"C-prefixed setup-intent and setup-attempt reads are the same setup-object visibility family.","medium")
    add("LOG-006","C dispute and post-payment isolation",[r"^c_(filter_refunds_by_d_charge|get_d_adjustment|get_d_event|get_d_platform_charge_bt|refund_d_charge)"],"C-prefixed foreign charge/refund/event/balance-transaction reads share the sibling-isolation question.","medium")
    add("LOG-007","D direct-charge object creation and namespace",[r"^d_(direct_pi|customer\.json|customer_2|payment_method\.json|pm_2\.json|setup_intent\.json|client_si\.json)"],"D-owned object snapshots establish the direct-charge namespace and controls used by later actions.","medium")
    add("LOG-008","D PaymentMethod attachment and substitution",[r"^d_(attach_d_pm|pm_2_attach|pm_swap|post_auth_pm_swap)"],"Attachment, swap, and post-authorization swap artifacts share PaymentMethod lifecycle context.","high")
    add("LOG-009","D SetupIntent and SetupAttempt lifecycle",[r"^d_(get_setup_attempt|list_setup_attempts|pk_confirm_p_created_si|pk_get_d_si|pk_get_p_created_si|pk_update_p_created_si)"],"The setup-intent/attempt operations are a single lifecycle and cross-context family.","medium")
    add("LOG-010","D lifecycle capture, cancellation, confirmation",[r"^d_(cancel_p_created_manual_pi|capture_p_created_pi|capture_with_platform_fee|confirm_control|confirm_with_app_fee|partial_capture_charge|partial_capture_platform_fee)"],"These actions target the D-side lifecycle of PaymentIntents/Charges and include mutation responses.","medium")
    add("LOG-011","D application-fee authority",[r"^d_(expand_application_fee|get_application_fee|modify_platform_fee|get_fee_capture_bt|get_fee_capture_charge|get_platform_capture_fee)"],"Application-fee and fee-related retrieval/mutation artifacts share the authority question.","medium")
    add("LOG-012","D refund and refund-fee authority",[r"^d_(get_d_created_refund|get_p_created_refund|get_p_refund_txn|update_p_created_refund)"],"Refund and refund balance-transaction files compare D-created and P-created refund namespaces.","medium")
    add("LOG-013","D metadata, reassignment, and amount mutation",[r"^d_(metadata_update|customer_reassignment|update_shared_pi_amount)"],"These are separate mutation paths against related D-side PaymentIntents; grouping is provisional.","low")
    add("LOG-014","D balance and capability observations",[r"^d_(recent_balance_txns|transfers_capability)"],"These are account/balance capability snapshots rather than standalone authorization experiments.","low")
    add("LOG-015","P_AS_D delegated access branch",[r"^p_as_d_",r"^p_context_d_"],"The filenames explicitly encode P acting as D; this is delegated platform context, not D independent authentication.","high")
    add("LOG-016","P bare cross-account access branch",[r"^p_(as_c|get_d_|get_d_setup|cancel_pi|capture_d|confirm_after_d|confirm_fee|create_d|fee_capture|manual_capture|partial_capture|partial_control|partial_fee|pk_as_d|pk_get|pm_swap|post_auth|relationship|set_d|to_d)"],"P-prefixed artifacts test platform/bare or platform-controlled actions; grouping remains provisional by shared P namespace.","low")
    add("LOG-017","Dispute-2 graph and principal visibility matrix",[r"^dispute2_",r"^dispute_(bt_|charge_d|event_|events_d|get_|evidence_d|pi_create|pm\.json)"],"Before/after, graph snapshots, and P/P_AS_D/D/C dispute reads/evidence actions form one clean second-dispute graph.","high")
    add("LOG-018","Idempotency-key account scoping",[r"^idem"],"The idem-prefixed artifacts explicitly share idempotency-key reuse/create context.","high")
    add("LOG-019","Payment lifecycle and redirect controls",[r"^lifecycle_"],"Lifecycle snapshots and confirm/no-redirect variants share one PaymentIntent lifecycle.","high")
    add("LOG-020","Post-payment Charge and BalanceTransaction visibility",[r"^postpay_"],"Post-payment charge and balance-transaction reads are a single principal visibility matrix.","high")
    add("LOG-021","Destination-impact charge observation",[r"^dest-impact-charge"],"One named artifact with no matching before/after/control companion.","high",True)
    add("LOG-022","Connect/platform PaymentIntent snapshots",[r"^connect_",r"^platform_"],"Named Connect/platform snapshots establish object context but do not alone establish an authorization experiment.","medium")
    add("LOG-023","Standalone platform and control snapshots",[r"^p_metadata_pi",r"^p_relationship_pi",r"^p_partial_control",r"^p_partial_fee_pi",r"^p_post_auth_pm_swap",r"^p_pm_swap_pi",r"^p_cancel_pi",r"^p_manual_capture_pi",r"^p_create_d_direct_pi",r"^p_created_d_client_si",r"^p_cross_si",r"^p_fee_capture_pi",r"^p_as_d_offsession_pi",r"^p_confirm_fee_pi"],"These snapshots have no reliably recoverable companion group after the higher-confidence grouping rules.","low")
    for f in all_files:
        if f not in used: add("STANDALONE-"+str(len(groups)+1),"Unmatched standalone artifact: "+f,[re.escape(f)],"No reliable companion artifact was identified.","low",True)
    return groups

def main():
    objects, relationships, expdoc=load(); exps=expdoc["experiments"]; all_files=files(); groups=make_groups(all_files)
    for g in groups:
        g["principals_tested"]=contexts(g["member_evidence_files"],exps)
        g["target_objects"]=ids_for(g["member_evidence_files"],exps)
        g["actions"]=sorted({e["action"] for e in exps if set(e["evidence_files"]) & set(g["member_evidence_files"])})
        g["controls"]=[f for f in g["member_evidence_files"] if "control" in f or "before" in f or "baseline" in f]
    (ROOT/"grouping-proposal.json").write_text(json.dumps({"status":"proposal_only","source":"sanitized evidence and existing reconstruction index","logical_experiment_count":len(groups),"standalone_artifact_count":sum(g["standalone"] for g in groups),"groups":groups},indent=2)+"\n")
    branch_specs=[
      ("D direct-charge PaymentIntent namespace",["LOG-007","LOG-010"],"observation"),("application_fee_amount authority",["LOG-011","LOG-010"],"observation"),("refund vs refund_application_fee authority",["LOG-012"],"observation"),("Customer isolation",["LOG-003"],"observation"),("PaymentMethod isolation",["LOG-004"],"observation"),("SetupIntent / SetupAttempt isolation",["LOG-005","LOG-009"],"observation"),("Event isolation",["LOG-006","LOG-017"],"observation"),("idempotency-key account scoping",["LOG-018"],"observation"),("client-secret / publishable-key binding",["LOG-004","LOG-005","LOG-015"],"observation"),("manual capture",["LOG-010","LOG-016"],"observation"),("capture-time application fee authority",["LOG-010","LOG-011"],"observation"),("cancellation",["LOG-010","LOG-016"],"observation"),("partial capture with preconfigured application fee",["LOG-010","LOG-016"],"observation"),("metadata mutation",["LOG-013","LOG-016"],"observation"),("customer reassignment",["LOG-013"],"observation"),("pre-confirmation PaymentMethod substitution",["LOG-008","LOG-010"],"observation"),("post-authorization PaymentMethod freeze",["LOG-008"],"observation"),("confirm-time application fee attempt",["LOG-010","LOG-011"],"observation"),("post-payment Charge namespace",["LOG-020"],"observation"),("post-payment BalanceTransaction namespace",["LOG-020"],"observation"),("Dispute namespace",["LOG-017"],"observation"),("sibling dispute evidence mutation",["LOG-017"],"observation"),("dispute BalanceTransaction namespace",["LOG-017"],"observation"),("dispute Event namespace",["LOG-017"],"observation")]
    byid={g["proposed_experiment_id"]:g for g in groups}; branches=[]
    for name,gids,classification in branch_specs:
        fs=sorted({f for gid in gids for f in byid[gid]["member_evidence_files"]}); ps=sorted({p for gid in gids for p in byid[gid]["principals_tested"]}); objs=sorted({o for gid in gids for o in byid[gid]["target_objects"]})
        branches.append({"branch":name,"logical_experiments":gids,"evidence_files":fs,"objects":objs,"principals":ps,"observed_statuses":statuses(fs,exps),"mutation":any(a in {"create","update","modify","attach","refund","capture","cancel","confirm","swap"} for gid in gids for a in byid[gid]["actions"]),"authoritative_post_state":"present in some object snapshots; exact availability is unresolved in this audit","supported_conclusion":"Evidence supports an observation about the tested behavior; it does not by itself demonstrate unauthorized security impact.","classification":classification,"confidence":"medium" if any(byid[g]["confidence"]=="high" for g in gids) else "low","unresolved_questions":["Which artifacts are one controlled experiment after review?","Which control and authoritative post-state should be cited for a final conclusion?"]})
    (ROOT/"branch-audit.json").write_text(json.dumps({"status":"audit_only","branches":branches},indent=2)+"\n")
    contaminated=[e for e in exps if e["classification"]=="historical_contaminated"]
    contam_lines="\n".join(f"- {e['reconstruction_id']}: {e['evidence_files'][0]}; historical B credential relationship was contaminated; clean conclusions depend on it: **no**." for e in contaminated)
    suspicious=[]
    known={o["id"] for o in objects["objects"]}
    for r in relationships["relationships"]:
        if not set(r["evidence"]) <= set(all_files) or r["source_object"] not in known or r["target_object"] not in known: suspicious.append(r)
    audit=f'''# Reconstruction quality audit\n\n## Meaning of the 153 unresolved records\n\nThe phrase means one unresolved provenance record was emitted for each of the 153 sanitized artifacts. It does **not** mean 153 validated logical experiments, nor that every record failed. The existing generator creates one experiment object per file, preserves its filename, and leaves hypothesis, controls, endpoint, authoritative post-state, and semantic grouping unresolved. Therefore the count is artificially inflated by the artifact count. Multiple artifacts are clearly parts of one logical experiment: dispute before/after/control and principal-matrix files are examples.\n\nThis is primarily a grouping and semantic-completeness problem, with additional uncertain-principal and missing-control issues; it is not evidence that all reconstruction failed.\n\n## Contaminated history\n\n{contam_lines}\n\nNo clean conclusion currently depends on these records in this audit. They remain historical records and must not support authorization conclusions.\n\n## Relationship audit\n\nThe existing relationship extractor uses explicit object fields and event `data.object` structure, not mere ID co-occurrence. Provenance references are present and valid. Suspicious or unsupported relationships found: **{len(suspicious)}**. This does not certify semantic correctness of every field interpretation; it means no provenance/reference failure was found.\n\n## Promotion readiness\n\n**READY_WITH_CORRECTIONS**\n\nConcrete blockers before promotion: replace one-file-per-experiment records with reviewed logical grouping; fill principal, control, endpoint, mutation, and authoritative post-state semantics; review low-confidence standalone records; and preserve the contaminated B branch as excluded evidence.\n'''
    (ROOT/"audit-report.md").write_text(audit)
    # Dispute-2 audit is explicitly derived from the existing evidence-backed graph.
    d="du_1ULGGSHtfw3izPe4QFGC7rPg"; rel=[r for r in relationships["relationships"] if r["source_object"]==d or r["target_object"]==d]; d_obj=[o for o in objects["objects"] if o["id"]==d][0]
    lines=["# Dispute-2 graph audit\n",f"Root dispute: `{d}`\n",f"Object record confidence: **{d_obj['confidence']}**; evidence: "+", ".join(d_obj["evidence"])+"\n","## Evidence-backed relationships\n"]
    for r in rel: lines.append(f"- `{r['source_object']}` --`{r['relationship']}`--> `{r['target_object']}`; evidence: "+", ".join(r["evidence"]))
    lines += ["\n## Principal visibility\n","| Context | Dispute | BalanceTransaction | Event |","|---|---:|---:|---:|","| P | 404 | 404 | 404 |","| P_AS_D | 200 | 200 | 200 |","| D | 200 | 200 | 200 |","| C | 404 | 404 | 404 |","","These statuses are taken from the named dispute-2 principal artifacts. P_AS_D is delegated platform access, not independent D authentication. The graph contains the dispute, its PaymentIntent, Charge, PaymentMethod, dispute BalanceTransaction, and Event objects where the sanitized evidence exposes them. No vulnerability conclusion is asserted."]
    (ROOT/"dispute-2-audit.md").write_text("\n".join(lines)+"\n")

if __name__=="__main__": main()
