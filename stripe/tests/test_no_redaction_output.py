import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bin"))
import recorder


class NoRedactionOutputTests(unittest.TestCase):
    def test_arbitrary_nested_response_is_preserved_and_printed(self):
        temp=tempfile.TemporaryDirectory(); self.addCleanup(temp.cleanup)
        root=Path(temp.name); exp=root/"experiments"/"EXP-FIXTURE"; exp.mkdir(parents=True)
        original_root=recorder.ROOT
        try:
            recorder.ROOT=root
            body=json.dumps({"client_secret":"fixture_client_secret","token":"fixture_token","url":"https://example.test/opaque","nested":{"unusual_field":["x",{"fingerprint":"fixture_fp"}]}} , separators=(",",":")).encode()
            metadata=recorder.record_response(exp,{"request_id":"REQ-FIXTURE"},body,404,"application/json",{"X-Fabricated":"all","Content-Type":"application/json"})
            raw=exp/"responses/REQ-FIXTURE.raw"
            self.assertEqual(raw.read_bytes(),body)
            self.assertEqual(metadata["response"]["sha256"],hashlib.sha256(body).hexdigest())
            self.assertEqual(metadata["response"]["headers"]["X-Fabricated"],"all")
            output=io.BytesIO(); text=io.TextIOWrapper(output,encoding="utf-8")
            original_stdout=sys.stdout
            try:
                sys.stdout=text
                recorder.print_stored_response(metadata)
                text.flush()
            finally:
                sys.stdout=original_stdout
            rendered=output.getvalue().decode()
            self.assertIn("fixture_client_secret",rendered)
            self.assertIn("fixture_token",rendered)
            self.assertIn("https://example.test/opaque",rendered)
            self.assertIn("fixture_fp",rendered)
            self.assertIn('"unusual_field"',rendered)
            self.assertEqual(metadata["response"]["sanitization_status"],"not_run")
        finally:
            recorder.ROOT=original_root

    def test_request_data_is_not_redacted(self):
        value="fixture_client_secret token=https://example.test/fingerprint"
        self.assertEqual(recorder.redacted_data(["payload="+value]), [("payload",value)])


if __name__ == "__main__": unittest.main()
