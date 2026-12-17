import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'bin'))
import agent
import recorder

class AgentTests(unittest.TestCase):
    def test_ambiguous_context_is_rejected(self):
        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            agent.verify_semantics('P_AS_D', 'C')

    def test_policy_is_read_only_and_bounded(self):
        p = agent.policy()
        self.assertEqual(p['mode'], 'test')
        self.assertEqual(p['approved_operations'], [{'method':'GET','path':'/v1/account'}])
        self.assertEqual(p['budget']['max_requests'], 13)


    def test_budget_is_enforced_before_request(self):
        plan={'budget':{'max_requests':1}}
        item={'method':'GET','path':'/v1/account','principal':'C','target':None}
        with patch.object(agent,'policy',return_value={'approved_principals':['C'],'budget':plan['budget']}):
            with self.assertRaisesRegex(ValueError,'budget'):
                agent.check(plan,item,1)


    def test_live_mode_credential_is_rejected(self):
        plan={'budget':{'max_requests':13}}; item={'method':'GET','path':'/v1/account','principal':'C','target':None}
        with patch.object(agent,'policy',return_value={'approved_principals':['C'],'budget':plan['budget']}), patch.object(agent.recorder.credentials,'require',return_value='sk_live_not_allowed'):
            with self.assertRaisesRegex(ValueError,'test-mode'):
                agent.check(plan,item,0)

    def test_pause_is_durable_and_timeout_is_ambiguous(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); exp=root/'experiments'/'EXP-X'; run=exp/'agent-runs'/'AGENT-X'; (exp/'requests').mkdir(parents=True); run.mkdir(parents=True)
            (exp/'experiment.json').write_text(json.dumps({'id':'EXP-X','hypothesis_id':'HYP-036'}))
            plan={'run_id':'AGENT-X','experiment_id':'EXP-X','status':'planned','next_index':0,'budget':{'max_requests':1,'timeout_seconds':1,'min_delay_seconds':0},'cases':[{'id':'C-bare','principal':'C','target':None,'kind':'positive','method':'GET','path':'/v1/account','status':'pending','classification':None,'request_id':None}]}
            (run/'plan.json').write_text(json.dumps(plan)); (run/'journal.jsonl').write_text('')
            with patch.object(agent,'ROOT',root), patch.object(agent,'policy',return_value={'approved_principals':['C'],'budget':plan['budget']}), patch.object(agent,'recorder') as rec, patch.object(agent.subprocess,'run',side_effect=agent.subprocess.TimeoutExpired('x',1)):
                rec.configured_account.return_value='acct_test_c'
                out=agent.run('AGENT-X')
            saved=json.loads((run/'plan.json').read_text())
            self.assertEqual(saved['status'],'paused'); self.assertEqual(saved['cases'][0]['status'],'ambiguous')


    def test_new_manifest_omits_bearer_value(self):
        class Response:
            status=200; headers={'Content-Type':'application/json'}
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def read(self): return b'{"id":"acct_test_c"}'
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); exp=root/'experiments'/'EXP-X'; (exp/'requests').mkdir(parents=True); (exp/'responses').mkdir(); (exp/'journal.jsonl').write_text(''); (exp/'experiment.json').write_text(json.dumps({'id':'EXP-X','lifecycle':'active'}))
            args=SimpleNamespace(experiment='EXP-X',principal='C',stripe_account_target=None,name='redaction',method='GET',path='/v1/account',data=[],dry_run=False,fixture=None,fixture_status=None,simulate_interruption=False)
            old_root,old_exp=recorder.ROOT,recorder.EXPERIMENTS
            try:
                recorder.ROOT=root; recorder.EXPERIMENTS=root/'experiments'
                with patch.object(recorder.credentials,'require',return_value='sk_test_secret_value'), patch.object(recorder.urllib.request,'urlopen',return_value=Response()): recorder.request_cmd(args)
                manifest=json.loads((exp/'requests'/'REQ-001.json').read_text())
            finally: recorder.ROOT,recorder.EXPERIMENTS=old_root,old_exp
            self.assertTrue(manifest['authorization_present']); self.assertNotIn('Authorization',json.dumps(manifest)); self.assertNotIn('sk_test_secret_value',json.dumps(manifest))

    def test_finding_classification_is_candidate_only(self):
        self.assertIn('candidate_finding',agent.CLASSIFICATIONS)
        self.assertNotIn('confirmed_finding',agent.CLASSIFICATIONS)

    def test_plan_preserves_existing_controls_and_matrix(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d); exp = root/'experiments'/'EXP-X'; exp.mkdir(parents=True)
            (exp/'experiment.json').write_text(json.dumps({'id':'EXP-X','hypothesis_id':'HYP-036'}))
            with patch.object(agent, 'ROOT', root), patch.object(agent.recorder, 'configured_account', side_effect=lambda p: 'acct_test_d' if p == 'P_AS_D' else 'acct_test_'+p.lower()), patch.object(agent.recorder, 'resolve_stripe_account_target', return_value='acct_test_target'):
                rid = agent.make_plan('EXP-X', 'HYP-036')
            plan = json.loads((exp/'agent-runs'/rid/'plan.json').read_text())
            self.assertEqual(plan['baseline_controls'], ['REQ-150','REQ-151','REQ-152','REQ-153','REQ-154','REQ-155'])
            self.assertEqual(len(plan['cases']), 13)

if __name__ == '__main__':
    unittest.main()
