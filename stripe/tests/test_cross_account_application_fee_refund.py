import json, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT/'bin'))
import recorder
import cross_account_application_fee_refund as workflow

class Response:
    def __init__(self,status,body,rid): self.status=status; self.body=json.dumps(body).encode(); self.headers={'Content-Type':'application/json','Request-Id':rid,'X-Stripe-Routing-Context-Priority-Tier':'api-testmode'}
    def __enter__(self): return self
    def __exit__(self,*a): return False
    def read(self): return self.body

class FeeRefundMock:
    def __init__(self,mode='denied'): self.mode=mode; self.calls=[]; self.refunded=False
    def __call__(self,req,timeout=30):
        path='/' + req.full_url.split('/',3)[-1].split('?',1)[0]; method=req.get_method(); auth=req.headers.get('Authorization',''); principal='R' if auth.endswith('_r') else 'P'; self.calls.append((method,path,principal,dict(req.headers),req.data.decode() if req.data else ''))
        if method=='GET' and path=='/v1/account': return Response(200,{'id':'acct_R' if principal=='R' else 'acct_P','object':'account','livemode':False,'charges_enabled':True,'capabilities':{'card_payments':'active','transfers':'active'}},'req-acct-'+principal)
        if method=='GET' and path=='/v1/accounts/acct_R': return Response(200,{'id':'acct_R','object':'account','livemode':False},'req-rel')
        if method=='POST' and path=='/v1/payment_intents': return Response(200,{'id':'pi_fee_ref','object':'payment_intent','amount':1000,'currency':'usd','application_fee_amount':100,'transfer_data':{'destination':'acct_R'},'status':'requires_confirmation','amount_received':0,'livemode':False},'req-create')
        if method=='GET' and path=='/v1/payment_intents/pi_fee_ref': return Response(200,{'id':'pi_fee_ref','object':'payment_intent','amount':1000,'application_fee_amount':100 if not self.refunded else 100,'transfer_data':{'destination':'acct_R'},'status':'succeeded','amount_received':1000,'latest_charge':'ch_fee_ref','livemode':False},'req-pi')
        if method=='POST' and path=='/v1/payment_intents/pi_fee_ref/confirm': return Response(200,{'id':'pi_fee_ref','status':'succeeded'},'req-confirm')
        if method=='GET' and path=='/v1/charges/ch_fee_ref': return Response(200,{'id':'ch_fee_ref','object':'charge','amount':1000,'payment_intent':'pi_fee_ref','application_fee':'fee_ref','transfer':'tr_fee_ref','captured':True,'refunded':False,'livemode':False},'req-charge')
        if method=='GET' and path=='/v1/transfers/tr_fee_ref': return Response(200,{'id':'tr_fee_ref','object':'transfer','amount':1000,'destination':'acct_R','source_transaction':'ch_fee_ref','destination_payment':'py_fee_ref','livemode':False},'req-transfer')
        if method=='GET' and path=='/v1/application_fees/fee_ref': return Response(200,{'id':'fee_ref','object':'application_fee','amount':100,'amount_refunded':50 if self.refunded else 0,'refunded':False,'account':'acct_R','charge':'py_fee_ref','livemode':False},'req-fee')
        if method=='GET' and path=='/v1/application_fees/fee_ref/refunds': return Response(200,{'object':'list','data':([{'id':'fr_1','object':'fee_refund','amount':50,'fee':'fee_ref','balance_transaction':'txn_fr','status':'succeeded'}] if self.refunded else [])},'req-list')
        if method=='POST' and path=='/v1/application_fees/fee_ref/refunds':
            if principal=='R':
                if self.mode=='success': self.refunded=True; return Response(200,{'id':'fr_r','object':'fee_refund','amount':50,'fee':'fee_ref'},'req-r-success')
                if self.mode=='timeout': raise TimeoutError('fee refund timeout')
                return Response(404,{'error':{'code':'resource_missing','message':'No such application fee'}},'req-r-denied')
            self.refunded=True; return Response(200,{'id':'fr_1','object':'fee_refund','amount':50,'fee':'fee_ref','balance_transaction':'txn_fr'},'req-p-control')
        if method=='GET' and path=='/v1/application_fees/fee_ref/refunds/fr_1': return Response(200,{'id':'fr_1','object':'fee_refund','amount':50,'fee':'fee_ref','balance_transaction':'txn_fr','livemode':False},'req-refund')
        if method=='GET' and path=='/v1/balance_transactions/txn_fr': return Response(200,{'id':'txn_fr','object':'balance_transaction','source':'fr_1','livemode':False},'req-bt')
        if method=='GET' and path=='/v1/refunds': return Response(200,{'object':'list','data':[]},'req-charge-refunds')
        if method=='GET' and path=='/v1/transfers/tr_fee_ref/reversals': return Response(200,{'object':'list','data':[]},'req-reversals')
        raise AssertionError((method,path,principal))

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); root=Path(self.tmp.name); self.exp=root/'experiments'/'EXP-068'
        for d in ('requests','responses','post-state','derived'): (self.exp/d).mkdir(parents=True)
        (self.exp/'experiment.json').write_text(json.dumps({'id':'EXP-068','hypothesis_id':'HYP-046','lifecycle':'active','request_records':[],'evidence_records':[]})); (self.exp/'journal.jsonl').write_text('')
        self.old=recorder.ROOT,recorder.EXPERIMENTS; recorder.ROOT=root; recorder.EXPERIMENTS=root/'experiments'
        self.cur=patch.object(recorder,'current',return_value={'active_experiment':'EXP-068','active_hypothesis':'HYP-046'}); self.acc=patch.object(recorder,'configured_account',side_effect=lambda p:'acct_P' if p=='P' else 'acct_R'); self.creds=patch.object(workflow.credentials,'require',side_effect=lambda _r,v:'sk_test_p' if v=='STRIPE_SECRET_KEY' else 'sk_test_r'); self.cur.start(); self.acc.start(); self.creds.start()
    def tearDown(self): self.creds.stop(); self.acc.stop(); self.cur.stop(); recorder.ROOT,recorder.EXPERIMENTS=self.old; self.tmp.cleanup()
    def run_workflow(self,mock=None): return workflow.run('EXP-068','k-fixture','k-r','k-p','k-confirm','R','acct_R','http://127.0.0.1:9',opener=mock or FeeRefundMock(),allow_test_mode_mutation=True,approval_token='I_UNDERSTAND')
    def test_denied_r_then_p_control_and_accounting(self):
        m=FeeRefundMock(); result=workflow.run('EXP-068','k-fixture','k-r','k-p','k-confirm','R','acct_R','http://127.0.0.1:9',opener=m,allow_test_mode_mutation=True,approval_token='I_UNDERSTAND'); self.assertEqual(result['r_status'],404); self.assertEqual(result['p_control_status'],200); self.assertEqual(result['fee_refund_id'],'fr_1'); self.assertFalse(any(x[0]=='POST' and x[2]=='R' and 'Stripe-account' in {k.title() for k in x[3]} for x in m.calls))
    def test_unexpected_r_success_stops_before_p_control(self):
        m=FeeRefundMock('success');
        with self.assertRaises(workflow.AuthorizationInvariantError): workflow.run('EXP-068','a','b','c','d','R','acct_R','http://127.0.0.1:9',opener=m,allow_test_mode_mutation=True,approval_token='I_UNDERSTAND')
        self.assertFalse(any(x[0]=='POST' and x[2]=='P' and 'application_fees' in x[1] for x in m.calls))
    def test_ambiguous_r_stops_and_reconciles_read_only(self):
        m=FeeRefundMock('timeout');
        with self.assertRaises(recorder.AmbiguousOutcome): workflow.run('EXP-068','a','b','c','d','R','acct_R','http://127.0.0.1:9',opener=m,allow_test_mode_mutation=True,approval_token='I_UNDERSTAND')
        self.assertTrue(any(x[0]=='GET' and 'application_fees/fee_ref' in x[1] for x in m.calls)); self.assertFalse(any(x[0]=='POST' and x[2]=='P' and 'application_fees' in x[1] for x in m.calls))
    def test_explicit_id_mismatch_and_gates_stop_before_network(self):
        m=FeeRefundMock()
        with self.assertRaises(PermissionError): workflow.run('EXP-068','a','b','c','d','R','acct_OTHER','http://127.0.0.1:9',opener=m,allow_test_mode_mutation=True,approval_token='I_UNDERSTAND')
        self.assertEqual(m.calls,[])
        with self.assertRaises(PermissionError): workflow.run('EXP-068','a','b','c','d','R','acct_R','http://127.0.0.1:9',opener=m,allow_test_mode_mutation=False,approval_token='I_UNDERSTAND')
    def test_duplicate_keys_rejected(self):
        with self.assertRaises(ValueError): workflow.run('EXP-068','same','same','p','c','R','acct_R','http://127.0.0.1:9',opener=FeeRefundMock(),allow_test_mode_mutation=True,approval_token='I_UNDERSTAND')
    def test_payload_and_ordering(self):
        m=FeeRefundMock(); workflow.run('EXP-068','a','b','c','d','R','acct_R','http://127.0.0.1:9',opener=m,allow_test_mode_mutation=True,approval_token='I_UNDERSTAND')
        create=next(x for x in m.calls if x[0]=='POST' and x[1]=='/v1/payment_intents'); self.assertIn('payment_method_types%5B%5D=card',create[4]); self.assertIn('transfer_data%5Bdestination%5D=acct_R',create[4]); order=[(x[0],x[1],x[2]) for x in m.calls]; self.assertLess(order.index(('POST','/v1/payment_intents/pi_fee_ref/confirm','P')),order.index(('POST','/v1/application_fees/fee_ref/refunds','R'))); self.assertEqual(len([x for x in m.calls if x[0]=='POST' and 'application_fees' in x[1]]),2)

    def test_fee_refund_retrieval_uses_fee_scoped_path(self):
        m=FeeRefundMock(); workflow.run('EXP-068','a','b','c','d','R','acct_R','http://127.0.0.1:9',opener=m,allow_test_mode_mutation=True,approval_token='I_UNDERSTAND')
        paths=[(x[0],x[1],x[2]) for x in m.calls]
        self.assertIn(('GET','/v1/application_fees/fee_ref/refunds/fr_1','P'),paths)
        self.assertNotIn(('GET','/v1/application_fee_refunds/fr_1','P'),paths)

    def test_cli_idempotency_key_propagation(self):
        seen={}
        def fake_run(*args,**kwargs): seen['args']=args; return {'ok':True}
        argv=['EXP-068','--fixture-idempotency-key','fixture-key','--recipient-principal','R','--recipient-account-id','acct_R','--recipient-refund-idempotency-key','r-key','--p-control-idempotency-key','p-key','--confirm-idempotency-key','confirm-key','--base-url','http://127.0.0.1:9']
        with patch.object(workflow,'run',side_effect=fake_run), patch.dict(workflow.os.environ,{'TRYSEC_ALLOW_TEST_MODE_MUTATION':'I_UNDERSTAND'}): workflow.main(argv)
        self.assertEqual(seen['args'][1:5],('fixture-key','r-key','p-key','confirm-key'))

    def test_exp068_preserves_actual_transmitted_confirmation_key(self):
        path=ROOT/'experiments'/'EXP-068/requests/REQ-FEE-REFUND-CONFIRM.json'
        if not path.exists(): self.skipTest('historical EXP-068 evidence unavailable')
        doc=json.loads(path.read_text()); headers=doc['response']['headers']
        actual=headers.get('Idempotency-Key') or headers.get('idempotency-key')
        self.assertEqual(actual,'exp068-confirm-20261022-2026-01'); self.assertNotEqual(actual,'exp068-confirm-20261022-01')

    def test_no_duplicate_financial_mutations_in_exp068_evidence(self):
        exp=ROOT/'experiments'/'EXP-068/requests'
        if not exp.exists(): self.skipTest('historical EXP-068 evidence unavailable')
        posts=[]
        for path in exp.glob('*.json'):
            doc=json.loads(path.read_text())
            if doc.get('method')=='POST': posts.append(path.name)
        self.assertEqual(len(posts),4); self.assertEqual(len(set(posts)),4)

if __name__=='__main__': unittest.main()
