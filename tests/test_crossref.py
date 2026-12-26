"""Malformed Crossref evidence must never confirm a citation as clean."""
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch, MagicMock

from retraction_check.crossref import CrossrefClient, ERROR

DOI = "10.9999/synthetic"
OTHER = "10.9999/other"


class TestCrossrefEvidence(unittest.TestCase):
    def test_offline_cli_rejects_bad_cache(self):
        good = {"doi": DOI, "fetched": time.time(), "status": "found",
                "message": {"DOI": DOI, "title": ["A paper"]}}
        bad = [
            [],
            {**good, "doi": OTHER},
            {**good, "message": {}},
            {**good, "message": {"DOI": OTHER}},
            {**good, "message": {"DOI": DOI, "title": "RETRACTED: A paper"}},
            {**good, "message": {"DOI": DOI, "updated-by": ["oops"]}},
            {**good, "message": {"DOI": DOI, "relation": None}},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            digest = hashlib.sha1(DOI.encode()).hexdigest()
            path = pathlib.Path(tmp) / "crossref" / digest[:2] / f"{digest}.json"
            path.parent.mkdir(parents=True)
            for rec in bad + [good]:
                with self.subTest(rec=rec):
                    path.write_text(json.dumps(rec))
                    p = subprocess.run([sys.executable, "-m", "retraction_check",
                        "--offline", "--no-rw", "--quiet", "--json", "--cache-dir",
                        tmp, "--doi", DOI], capture_output=True, text=True)
                    expected = 0 if rec == good else 3
                    self.assertEqual(p.returncode, expected, p.stdout + p.stderr)
                    self.assertNotIn("Traceback", p.stderr)
                    self.assertEqual(json.loads(p.stdout)["results"][0]["status"],
                                     "clean" if expected == 0 else "unchecked")

    def test_live_response_invalid_message_not_cached(self):
        with tempfile.TemporaryDirectory() as tmp:
            client = CrossrefClient(cache_dir=pathlib.Path(tmp))
            for payload in [[], {}, {"message": {"DOI": OTHER}},
                            {"message": {"DOI": DOI, "updated-by": "bad"}}]:
                with self.subTest(payload=payload):
                    response = MagicMock()
                    response.__enter__.return_value.read.return_value = json.dumps(payload).encode()
                    with patch("urllib.request.urlopen", return_value=response):
                        self.assertEqual(client.fetch(DOI)["status"], ERROR)
                    self.assertFalse(client._path(DOI).exists())


if __name__ == "__main__":
    unittest.main()
