import json, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'bin'))
import accounts_v2
import recorder

class Response:
    def __init__(self, status, body, request_id='req-v2'):
        self.status=status; self.body=json.dumps(body).encode(); self.headers={'Content-Type':'application/json','Request-Id':request_id,'X-Stripe-Routing-Context-Priority-Tier':'api-testmode'}
    def __enter__(self): return self
    def __exit__(self,*a): return False
    def read(self): return self.body

class V2Mock:
    def __init__(self, body=None, status=200): self.body=body; self.status=status; self.calls=[]
    def __call__(self, request, timeout=30):
        self.calls.append(request)
        return Response(self.status, self.body or {'id':'acct_D','object':'v2.core.account','livemode':False,'configuration':{'recipient':{'capabilities':{'stripe_balance':{'stripe_transfers':{'status':'active','status_details':[]}}}}},'requirements':{}})

class AccountsV2Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); root=Path(self.temp.name); self.exp=root/'experiments'/'EXP-066'
        for n in ('requests','responses','post-state','derived'): (self.exp/n).mkdir(parents=True)
        (self.exp/'experiment.json').write_text(json.dumps({'id':'EXP-066','lifecycle':'active','hypothesis_id':'HYP-045','request_records':[],'evidence_records':[]})); (self.exp/'journal.jsonl').write_text('')
        self.old=recorder.ROOT,recorder.EXPERIMENTS; recorder.ROOT=root; recorder.EXPERIMENTS=root/'experiments'
        self.current=patch.object(recorder,'current',return_value={'active_experiment':'EXP-066','active_hypothesis':'HYP-045'}); self.accounts=patch.object(recorder,'configured_account',side_effect=lambda p:'acct_P' if p=='P' else 'acct_D'); self.creds=patch.object(accounts_v2.credentials,'require',return_value='sk_test_p'); self.current.start(); self.accounts.start(); self.creds.start()
    def tearDown(self): self.creds.stop(); self.accounts.stop(); self.current.stop(); recorder.ROOT,recorder.EXPERIMENTS=self.old; self.temp.cleanup()
    def test_v2_request_and_recipient_success(self):
        mock=V2Mock(); result=accounts_v2.retrieve('EXP-066','acct_D','http://127.0.0.1:9',opener=mock,attempt_id='REQ-V2-001')
        req=mock.calls[0]; self.assertIn('/v2/core/accounts/acct_D?',req.full_url); self.assertIn('include%5B0%5D=configuration.recipient',req.full_url); self.assertIn('include%5B1%5D=requirements',req.full_url); self.assertNotIn('include%5B%5D',req.full_url); self.assertEqual(__import__('urllib.parse',fromlist=['parse_qsl']).parse_qsl(__import__('urllib.parse',fromlist=['urlsplit']).urlsplit(req.full_url).query), [('include[0]','configuration.recipient'),('include[1]','requirements')]); self.assertEqual(req.headers.get('Stripe-version'),accounts_v2.V2_API_VERSION); self.assertEqual(req.headers.get('X-bug-bounty'),'biston_c_k'); self.assertNotIn('Stripe-account',{k.title() for k in req.headers}); self.assertEqual(result['recipient_transfer_status'],'active')
    def test_explicit_r_target_is_used_without_fallback(self):
        mock=V2Mock({'id':'acct_R','object':'v2.core.account','livemode':False,'configuration':{'recipient':{'capabilities':{'stripe_balance':{'stripe_transfers':{'status':'active'}}}}}})
        accounts_v2.retrieve('EXP-066','acct_R','http://127.0.0.1:9',opener=mock,attempt_id='REQ-V2-R')
        self.assertIn('/v2/core/accounts/acct_R?', mock.calls[0].full_url)

    def test_missing_account_id_is_cli_required(self):
        with self.assertRaises(SystemExit): accounts_v2.main(['EXP-066'])

    def test_malformed_account_id_does_not_transmit(self):
        mock=V2Mock()
        with self.assertRaises(ValueError): accounts_v2.retrieve('EXP-066','D','http://127.0.0.1:9',opener=mock,attempt_id='REQ-V2-BAD')
        self.assertEqual(mock.calls, [])

    def test_missing_recipient_is_inconclusive(self):
        result=accounts_v2.retrieve('EXP-066','acct_D','http://127.0.0.1:9',opener=V2Mock({'id':'acct_D','object':'v2.core.account','livemode':False,'requirements':{}}),attempt_id='REQ-V2-002'); self.assertEqual(result['classification'],'inconclusive'); self.assertFalse(result['recipient_configuration_present'])
    def test_identity_mismatch(self):
        with self.assertRaises(PermissionError): accounts_v2.retrieve('EXP-066','acct_D','http://127.0.0.1:9',opener=V2Mock({'id':'acct_OTHER','object':'v2.core.account','livemode':False}),attempt_id='REQ-V2-003')
    def test_v2_compatibility_errors_are_inconclusive(self):
        for i,code in enumerate(accounts_v2.ERROR_CODES,10):
            result=accounts_v2.retrieve('EXP-066','acct_D','http://127.0.0.1:9',opener=V2Mock({'error':{'code':code,'message':'safe'}},400),attempt_id=f'REQ-V2-{i}')
            self.assertEqual(result['classification'],'inconclusive'); self.assertEqual(result['error_code'],code)
    def test_error_summary_redacts_secrets(self):
        result=accounts_v2.retrieve('EXP-066','acct_D','http://127.0.0.1:9',opener=V2Mock({'error':{'code':'accounts_v2_access_blocked','message':'Bearer sk_test_secret client_secret=hidden'}},400),attempt_id='REQ-V2-005')
        text=json.dumps(result); self.assertNotIn('sk_test_',text); self.assertNotIn('client_secret=hidden',text)
    def test_v1_behavior_and_evidence_are_not_touched(self):
        mock=V2Mock(); accounts_v2.retrieve('EXP-066','acct_D','http://127.0.0.1:9',opener=mock,attempt_id='REQ-V2-004')
        record=json.loads((self.exp/'requests'/'REQ-V2-004.json').read_text()); self.assertFalse(record['mutation']); self.assertTrue(record['response']['raw_artifact'].startswith('experiments/EXP-066/responses/'))

if __name__=='__main__': unittest.main()
