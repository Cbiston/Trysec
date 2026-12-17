import argparse
import sys
import tempfile
import unittest
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
import recorder


class RequestDataPairTests(unittest.TestCase):
    def test_one_parameter(self):
        self.assertEqual(recorder.data_pairs(["amount=1000"]), [("amount", "1000")])

    def test_two_parameters_preserve_order(self):
        self.assertEqual(recorder.data_pairs(["account=acct_123", "currency=usd"]), [("account", "acct_123"), ("currency", "usd")])

    def test_nested_stripe_brackets_are_literal_keys(self):
        self.assertEqual(recorder.data_pairs(["components[balances][enabled]=true"]), [("components[balances][enabled]", "true")])

    def test_value_with_equals_and_ampersand_is_not_split(self):
        value="https://example.test/?a=1&b=2"
        self.assertEqual(recorder.data_pairs(["metadata[url]="+value]), [("metadata[url]", value)])

    def test_duplicate_keys_are_preserved(self):
        self.assertEqual(recorder.data_pairs(["expand[]=customer", "expand[]=payment_method"]), [("expand[]", "customer"), ("expand[]", "payment_method")])

    def test_empty_value_is_preserved(self):
        self.assertEqual(recorder.data_pairs(["metadata[empty]="]), [("metadata[empty]", "")])

    def test_malformed_parameter_fails_before_network(self):
        with self.assertRaises(SystemExit): recorder.data_pairs(["missing_separator"])

    def test_urlencode_uses_the_same_ordered_pairs(self):
        pairs=recorder.data_pairs(["account=acct_test", "components[balances][enabled]=true", "items[0][price]=price_123", "items[0][quantity]=1"])
        encoded_pairs, wire=recorder.encoded_data(["account=acct_test", "components[balances][enabled]=true", "items[0][price]=price_123", "items[0][quantity]=1"])
        self.assertEqual(wire, b"account=acct_test&components%5Bbalances%5D%5Benabled%5D=true&items%5B0%5D%5Bprice%5D=price_123&items%5B0%5D%5Bquantity%5D=1")
        self.assertEqual(encoded_pairs, pairs)
        self.assertEqual(pairs, [("account", "acct_test"), ("components[balances][enabled]", "true"), ("items[0][price]", "price_123"), ("items[0][quantity]", "1")])

    def test_dry_run_evidence_representation_matches_pairs(self):
        raw=["account=acct_test", "components[balances][enabled]=true"]
        logical=recorder.data_pairs(raw)
        self.assertEqual(logical, [("account", "acct_test"), ("components[balances][enabled]", "true")])
        encoded_pairs, wire=recorder.encoded_data(raw)
        self.assertEqual(encoded_pairs, logical)
        self.assertEqual(wire.decode(), "account=acct_test&components%5Bbalances%5D%5Benabled%5D=true")


if __name__ == "__main__": unittest.main()
