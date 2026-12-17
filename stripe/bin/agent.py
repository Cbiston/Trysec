#!/usr/bin/env python3
"""Bounded supervised orchestration over the durable research recorder."""
from __future__ import annotations
import argparse, json, os, subprocess, time, uuid
from datetime import datetime, timezone
from pathlib import Path
import recorder
ROOT=Path(__file__).resolve().parent.parent
POLICY=ROOT/'config/agent-policy.json'
CLASSIFICATIONS={'expected_behavior','observation','anomaly','candidate_finding'}
def now(): return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00','Z')
def policy(): return json.loads(POLICY.read_text())
def atomic(path,obj):
    tmp=path.with_name(path.name+'.tmp'); tmp.write_text(json.dumps(obj,indent=2)+'\n'); os.replace(tmp,path)
def journal(path,event,**fields):
    with path.open('a') as f: f.write(json.dumps({'timestamp':now(),'event':event,**fields},separators=(',',':'))+'\n')
def exp_path(eid):
    path=ROOT/'experiments'/eid
    if not (path/'experiment.json').is_file(): raise ValueError('unknown experiment')
    return path
def verify_semantics(principal,target):
    if principal=='P_AS_D' and target is not None: raise ValueError('ambiguous P_AS_D plus explicit Stripe-Account target')
    if target is not None and not recorder.resolve_stripe_account_target(target).startswith('acct_'): raise ValueError('target is not an account identifier')
    if principal=='P_AS_D' and recorder.configured_account('P_AS_D') != recorder.configured_account('D'): raise ValueError('P_AS_D does not resolve to D')
def matrix():
    return [('P-target-C','P','C','positive'),('P-target-R','P','R','positive'),('P-target-U','P','U','negative'),('C-bare','C',None,'positive'),('C-self','C','C','positive'),('C-target-D','C','D','negative'),('D-target-C','D','C','negative'),('D-target-U','D','U','negative'),('U-bare','U',None,'positive'),('U-self','U','U','positive'),('U-target-D','U','D','negative'),('P_AS_D-bare','P_AS_D',None,'positive'),('D-self','D','D','positive')]
def make_plan(eid,hypothesis):
    if hypothesis!='HYP-036': raise ValueError('only HYP-036 is enabled')
    if json.loads((exp_path(eid)/'experiment.json').read_text()).get('hypothesis_id')!=hypothesis: raise ValueError('experiment/hypothesis mismatch')
    if {'method':'GET','path':'/v1/account'} not in policy()['approved_operations']: raise ValueError('policy does not approve account reads')
    cases=[]
    for cid,principal,target,kind in matrix():
        if principal not in policy()['approved_principals']: raise ValueError('principal not approved')
        verify_semantics(principal,target)
        cases.append({'id':cid,'principal':principal,'target':target,'kind':kind,'method':'GET','path':'/v1/account','status':'pending','classification':None,'request_id':None})
    rid='AGENT-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]; run=exp_path(eid)/'agent-runs'/rid; run.mkdir(parents=True)
    plan={'schema':'research-agent/1','run_id':rid,'experiment_id':eid,'hypothesis_id':hypothesis,'status':'planned','next_index':0,'budget':policy()['budget'],'baseline_controls':['REQ-150','REQ-151','REQ-152','REQ-153','REQ-154','REQ-155'],'precedence':'P_AS_D without a target is delegated D; explicit P_AS_D targets are rejected as ambiguous.','cases':cases}
    atomic(run/'plan.json',plan); journal(run/'journal.jsonl','plan_created'); return rid
def locate(rid):
    for p in (ROOT/'experiments').glob('*/agent-runs/'+rid+'/plan.json'): return p.parent
    raise ValueError('unknown agent run')
def check(plan,item,count):
    if count>=policy()['budget']['max_requests']: raise ValueError('request budget exhausted')
    if item['method']!='GET' or item['path']!='/v1/account': raise ValueError('operation not approved')
    if item['principal'] not in policy()['approved_principals']: raise ValueError('principal not approved')
    verify_semantics(item['principal'],item['target'])
    secret=recorder.credentials.require(ROOT, recorder.credential_variable(item['principal']))
    if not secret.startswith('sk_test_'): raise ValueError('agent requires a Stripe test-mode credential')
def analyze(plan,item,reqid):
    rec=json.loads((exp_path(plan['experiment_id'])/'requests'/(reqid+'.json')).read_text()); response=rec.get('response')
    if not response or rec.get('response_missing'): return 'anomaly',{'reason':'response missing'}
    try: body=json.loads((ROOT/response['raw_artifact']).read_text())
    except (OSError,UnicodeDecodeError,json.JSONDecodeError): return 'anomaly',{'reason':'invalid JSON'}
    status= response.get('status'); returned=body.get('id') if isinstance(body,dict) else None
    expected=recorder.configured_account(item['target'] or ('D' if item['principal']=='P_AS_D' else item['principal']))
    if item['kind']=='positive':
        return ('expected_behavior',{'status':status,'returned_account':returned}) if status==200 and returned==expected else ('anomaly',{'status':status,'returned_account':returned,'expected_account':expected})
    if status in {400,403,404}: return 'expected_behavior',{'status':status,'error_code':body.get('error',{}).get('code') if isinstance(body,dict) else None}
    if status==200 and returned==recorder.configured_account(item['target']): return 'candidate_finding',{'status':status,'returned_account':returned,'impact':'unauthorized account context exposed'}
    return 'anomaly',{'status':status,'returned_account':returned}
def run(rid,pause_after=None):
    run_dir=locate(rid); path=run_dir/'plan.json'; plan=json.loads(path.read_text())
    if plan['status'] in {'completed','blocked'}: raise ValueError('run is not resumable')
    count=sum(x['status'] in {'completed','ambiguous'} for x in plan['cases']); plan['status']='running'; atomic(path,plan); journal(run_dir/'journal.jsonl','run_started')
    for index in range(plan['next_index'],len(plan['cases'])):
        item=plan['cases'][index]
        if item['status']!='pending': continue
        if pause_after is not None and count>=pause_after:
            plan['status']='paused'; plan['next_index']=index; atomic(path,plan); journal(run_dir/'journal.jsonl','paused',next_index=index); return plan
        check(plan,item,count); args=[str(ROOT/'bin/research'),'request',plan['experiment_id'],'--principal',item['principal'],'--name',item['id'],'--method','GET','--path','/v1/account']
        if item['target'] is not None: args += ['--stripe-account-target',item['target']]
        journal(run_dir/'journal.jsonl','request_authorized',case_id=item['id'])
        try: result=subprocess.run(args,cwd=ROOT,capture_output=True,text=True,timeout=plan['budget']['timeout_seconds'],check=False)
        except subprocess.TimeoutExpired:
            item.update(status='ambiguous',classification='anomaly'); plan['status']='paused'; plan['next_index']=index+1; atomic(path,plan); journal(run_dir/'journal.jsonl','request_ambiguous',case_id=item['id']); break
        if result.returncode!=0:
            item.update(status='ambiguous',classification='anomaly'); plan['status']='paused'; plan['next_index']=index+1; atomic(path,plan); journal(run_dir/'journal.jsonl','request_failed',case_id=item['id']); break
        reqs=sorted((exp_path(plan['experiment_id'])/'requests').glob('REQ-*.json'),key=lambda x:x.stat().st_mtime_ns); reqid=json.loads(reqs[-1].read_text())['request_id']; classification,details=analyze(plan,item,reqid)
        item.update(status='completed',request_id=reqid,classification=classification,details=details); count+=1; plan['next_index']=index+1; atomic(path,plan); journal(run_dir/'journal.jsonl','response_analyzed',case_id=item['id'],request_id=reqid,classification=classification); time.sleep(plan['budget']['min_delay_seconds'])
    if plan['status']=='running' and all(x['status']!='pending' for x in plan['cases']): plan['status']='completed'
    atomic(path,plan); journal(run_dir/'journal.jsonl','run_finished',status=plan['status']); atomic(run_dir/'summary.json',{'run_id':rid,'experiment_id':plan['experiment_id'],'status':plan['status'],'cases':plan['cases'],'finding_candidates':[x['id'] for x in plan['cases'] if x['classification']=='candidate_finding']}); (run_dir/'security-report.md').write_text('# Supervised agent run\n\nNo finding was automatically confirmed or submitted.\n'); return plan
def pause(rid):
    run_dir=locate(rid); path=run_dir/'plan.json'; plan=json.loads(path.read_text()); plan['status']='paused'; atomic(path,plan); journal(run_dir/'journal.jsonl','paused',next_index=plan['next_index'])
def main(argv):
    p=argparse.ArgumentParser(prog='research agent'); s=p.add_subparsers(dest='command',required=True); a=s.add_parser('plan'); a.add_argument('hypothesis'); a.add_argument('--experiment',required=True); r=s.add_parser('run'); r.add_argument('run_id'); r.add_argument('--pause-after',type=int); q=s.add_parser('pause'); q.add_argument('run_id'); args=p.parse_args(argv)
    try:
        if args.command=='plan': print(make_plan(args.experiment,args.hypothesis))
        elif args.command=='run': print(json.dumps(run(args.run_id,args.pause_after),indent=2))
        else: pause(args.run_id); print(args.run_id)
    except (ValueError,OSError) as exc: raise SystemExit(str(exc))
if __name__=='__main__': main()
