import os, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]; sys.path.insert(0,str(ROOT/'bin'))
import payment_link_race_firefox as harness

class Tests(unittest.TestCase):
    def test_accepts_only_test_payment_link_url(self):
        self.assertEqual(harness.validate_link('https://buy.stripe.com/test_ABC123'), 'https://buy.stripe.com/test_ABC123')
        with self.assertRaises(ValueError): harness.validate_link('https://buy.stripe.com/live_ABC123')
        with self.assertRaises(ValueError): harness.validate_link('https://evil.example/test_ABC123')

    def test_execution_requires_explicit_gate_and_refuses_repeat_marker(self):
        with tempfile.TemporaryDirectory() as td:
            old=harness.EXP; oldd=harness.DERIVED
            try:
                harness.EXP=Path(td); harness.DERIVED=Path(td)/'derived'; harness.DERIVED.mkdir()
                args=type('A',(),{'execute_once':False})()
                with self.assertRaises(PermissionError): harness.require_execution_gate(args)
                args.execute_once=True
                with patch.dict(os.environ, {'TRYSEC_ALLOW_TEST_MODE_BROWSER':'I_UNDERSTAND'}):
                    harness.require_execution_gate(args)
                    (harness.DERIVED/'firefox-race-execution.json').write_text('{}')
                    with self.assertRaises(PermissionError): harness.require_execution_gate(args)
            finally:
                harness.EXP=old; harness.DERIVED=oldd

    def test_overlap_is_client_interval_only(self):
        a={'dispatch_monotonic_ns':10,'response_monotonic_ns':30}
        b={'dispatch_monotonic_ns':20,'response_monotonic_ns':40}
        self.assertTrue(harness.overlap(a,b))
        self.assertFalse(harness.overlap({'dispatch_monotonic_ns':10,'response_monotonic_ns':15},{'dispatch_monotonic_ns':20,'response_monotonic_ns':30}))

    def test_id_extraction_is_sanitized(self):
        s,p=harness.extract_ids('https://example.test/cs_test_abc?payment_intent=pi_123')
        self.assertEqual(s,['cs_test_abc']); self.assertEqual(p,['pi_123'])

if __name__=='__main__': unittest.main()
