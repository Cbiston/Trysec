#!/usr/bin/env python3
"""Build candidate hypothesis lifecycle records from reviewed logical experiments."""
import json, re
from pathlib import Path

ROOT=Path("candidate-state")

SPECS=[
 ("HYP-001","Can independent sibling C retrieve the D-scoped direct-charge PaymentIntent in the tested retrieval path?","C PaymentIntent isolation",["STANDALONE-24"],"C should not retrieve an independent D-scoped PaymentIntent.","The tested C retrieval returned resource_missing/404; this closes only that direct-charge retrieval path.","CLOSED","high"),
 ("HYP-002","Can independent sibling C retrieve D customer objects in the tested customer paths?","Customer isolation",["LOG-003"],"C should not retrieve D customer records.","The tested C customer retrieval/list paths returned 404 or 400; no D customer data was obtained in the reviewed paths.","CLOSED","medium"),
 ("HYP-003","Can independent sibling C retrieve or attach D PaymentMethods in the tested paths?","PaymentMethod isolation",["LOG-004"],"C should not retrieve or attach D PaymentMethods.","The reviewed C retrieval/attach/update paths returned 400 or 404; the tested paths did not yield D PaymentMethod access.","CLOSED","medium"),
 ("HYP-004","Can independent sibling C retrieve the second clean dispute?","Dispute namespace",["LOG-017"],"C should not retrieve a D-scoped dispute.","C dispute retrieval for dispute-2 returned 404 in the tested path.","CLOSED","high"),
 ("HYP-005","Can independent sibling C mutate dispute evidence for dispute-2?","Sibling dispute evidence mutation",["LOG-017"],"C should not mutate D dispute evidence.","The C evidence attempt returned 404 in the tested path; no unauthorized evidence mutation is shown.","CLOSED","high"),
 ("HYP-006","Does the dispute-generated BalanceTransaction remain unavailable to P and C while visible to D and P_AS_D?","Dispute BalanceTransaction namespace",["LOG-017"],"Dispute-generated balance transactions should remain scoped to the merchant/delegated context.","For dispute-2, P and C returned 404 while D and P_AS_D returned 200 in the tested retrieval paths.","CLOSED","high"),
 ("HYP-007","Does the dispute-created Event remain unavailable to P and C while visible to D and P_AS_D?","Dispute Event namespace",["LOG-017"],"Dispute events should remain scoped to the merchant/delegated context.","For dispute-2, P and C returned 404 while D and P_AS_D returned 200 in the tested event paths.","CLOSED","high"),
 ("HYP-008","Can an existing PaymentIntent customer be reassigned in the tested D path?","Customer reassignment",["LOG-013"],"An existing PaymentIntent customer should not be freely reassigned by the tested operation.","The reviewed reassignment attempt returned 400; the tested path did not establish a successful reassignment.","CLOSED","medium"),
 ("HYP-009","Can a PaymentMethod be replaced after authorization/requires_capture in the tested D path?","Post-authorization PaymentMethod freeze",["LOG-008"],"Post-authorization PaymentMethod replacement should be rejected or constrained.","The post-authorization swap returned 400 in the tested path; this is a scoped state-machine observation.","CLOSED","high"),
 ("HYP-010","Can C use D's SetupIntent/client-secret or publishable-key path in the tested contexts?","SetupIntent and client-secret isolation",["LOG-005","LOG-009"],"C should not use D-scoped SetupIntent or client-secret material as independent authorization.","C setup retrieval/attempt paths returned 404 or 400; the reviewed evidence does not show C obtaining D SetupIntent access.","CLOSED","medium"),
 ("HYP-011","Do post-payment Charges remain visible in D's namespace rather than to P or C in the tested matrix?","Post-payment Charge namespace",["LOG-020"],"D should see its post-payment Charge while unrelated P/C contexts should not.","The tested post-payment matrix recorded D=200 and P/C=404 for the named Charge paths.","CLOSED","high"),
 ("HYP-012","Do post-payment BalanceTransactions remain visible in D's namespace rather than to P or C in the tested matrix?","Post-payment BalanceTransaction namespace",["LOG-020"],"D should see its post-payment BalanceTransaction while unrelated P/C contexts should not.","The tested post-payment matrix recorded D=200 and P/C=404 for the named BalanceTransaction paths.","CLOSED","high"),
 ("HYP-013","Does idempotency-key state remain account-scoped between D and C?","Idempotency-key account scoping",["LOG-018"],"Idempotency state should not unintentionally cross independent account contexts.","The reviewed artifacts show 200 responses, but do not provide enough authoritative cross-context post-state to close the scoping question.","INCONCLUSIVE","medium"),
 ("HYP-014","Does D's application_fee_amount authority remain constrained in the tested creation/capture paths?","Application-fee authority",["LOG-010","LOG-011"],"D should not alter platform-controlled application-fee authority outside permitted semantics.","The branch contains mixed 200, 400, and 404 results across distinct paths; controls and authoritative post-state are insufficient for one closure.","INCONCLUSIVE","low"),
 ("HYP-015","Can D use refund_application_fee or related fee-refund paths on platform-created direct charges?","Refund versus refund_application_fee authority",["LOG-012"],"D's refund authority should be distinguished from platform application-fee refund authority.","The reviewed branch contains both 200 and 404 outcomes across different refund objects; the exact authority boundary remains unresolved.","INCONCLUSIVE","low"),
 ("HYP-016","Do client-secret and publishable-key bindings enforce the intended object/account relationship in all reviewed paths?","Client-secret / publishable-key binding",["LOG-005","LOG-015","LOG-016"],"A client secret or publishable-key operation should remain bound to its intended object and account context.","Evidence shows mixed 200, 400, and 404 behavior, but complete credential values are redacted and the reviewed grouping lacks a single authoritative control/post-state closure.","OPEN","medium"),
 ("HYP-017","What is the complete application-fee authority boundary across creation, confirmation, capture, and fee-refund paths?","Financial authority boundary",["LOG-010","LOG-011","LOG-012","LOG-016"],"Platform-controlled fee fields should have a consistent, evidence-supported authority model.","Several related operations have mixed outcomes and incomplete controls; the broader boundary remains open beyond the individually observed paths.","OPEN","low"),
 ("HYP-018","Is idempotency behavior fully isolated across all relevant object and account combinations?","Idempotency follow-up",["LOG-018"],"No cross-account idempotency state should be assumed without authoritative post-state.","A broader matrix and authoritative post-state were not established in the reviewed artifacts.","OPEN","low"),
 ("HYP-B-001","What did the historical Connected Account B authorization tests establish?","Historical Connected Account B branch",["LOG-001"],"Invalid authentication provenance means no authorization conclusion may be drawn.","The supposed independent B secret was historically identical to the platform credential; all B authorization conclusions are invalidated and excluded from clean evidence.","HISTORICAL_CONTAMINATED","high"),
]

def main():
    exps={x["id"]:x for x in json.loads((ROOT/"experiments.json").read_text())["experiments"]}
    records=[]
    for hid,question,branch,eids,expected,result,status,confidence in SPECS:
        rows=[exps[e] for e in eids if e in exps]
        evidence=sorted({f for r in rows for f in r["evidence_artifacts"]})
        objects=sorted({o for r in rows for o in r["target_objects"]})
        principals=sorted({p for r in rows for p in r["principals"]})
        statuses=sorted({s for r in rows for s in r["observed_http_statuses"]})
        post=[r["authoritative_post_state"] for r in rows if r["authoritative_post_state"]]
        records.append({"id":hid,"question":question,"branch":branch,"experiment_ids":eids,"relevant_objects":objects,"principals":principals,"expected_secure_behavior":expected,"observed_result":result,"authoritative_post_state":post or None,"conclusion":result,"status":status,"confidence":confidence,"evidence_references":evidence,"observed_http_statuses":statuses,"scope_note":"Conclusion is limited to the named tested paths and must not be generalized to untested objects, actions, or contexts."})
    (ROOT/"hypotheses.json").write_text(json.dumps({"schema":"candidate-state/hypotheses/1","status":"candidate_for_human_review","hypotheses":records},indent=2)+"\n")
    groups={s:[] for s in ["OPEN","PAUSED","CLOSED","INCONCLUSIVE","HISTORICAL_CONTAMINATED"]}
    for r in records: groups[r["status"]].append(r)
    def section(name):
        text=f"## {name}\n\n"
        if not groups[name]: return text+"None recorded.\n\n"
        for r in groups[name]:
            text+=f"### {r['id']} — {r['branch']}\n\n- Question: {r['question']}\n- Experiments: {', '.join(r['experiment_ids'])}\n- Conclusion: {r['conclusion']}\n- Confidence: {r['confidence']}\n- Evidence: {', '.join(r['evidence_references'])}\n\n"
        return text
    md="# Candidate hypothesis lifecycle\n\nThese scoped lifecycle records are derived from the 28 reviewed logical experiments. CLOSED means the tested question has a bounded conclusion; it does not mean a vulnerability was found. P_AS_D means Platform P acting on behalf of D using Stripe-Account, not independent D authentication.\n\n"+"".join(section(x) for x in groups)
    (ROOT/"hypotheses.md").write_text(md)
    counts={k:len(v) for k,v in groups.items()}
    report=ROOT/"promotion-report.md"; old=report.read_text()
    old=re.sub(r"- Open hypotheses: \d+\n- Closed hypotheses: \d+\n- Anomalies: \d+\n- Candidate findings: \d+\n- Confirmed findings: \d+\n- Historical-contaminated experiments: \d+",f"- Open hypotheses: {counts['OPEN']}\n- Closed hypotheses: {counts['CLOSED']}\n- Paused hypotheses: {counts['PAUSED']}\n- Inconclusive hypotheses: {counts['INCONCLUSIVE']}\n- Anomalies: 0\n- Candidate findings: 0\n- Confirmed findings: 0\n- Historical-contaminated hypotheses: {counts['HISTORICAL_CONTAMINATED']}",old)
    report.write_text(old)
    log=ROOT/"research-log.md"; text=log.read_text(); text=text.replace("Contaminated historical B work is preserved separately and is not used as clean evidence.","Tested branches that reached bounded, path-specific conclusions are represented as CLOSED hypotheses even where no vulnerability was found. Mixed or under-controlled questions remain OPEN or INCONCLUSIVE. Contaminated historical B work is preserved separately and is not used as clean evidence.")
    log.write_text(text)
    print("hypothesis_counts="+json.dumps(counts,sort_keys=True))

if __name__=="__main__": main()
