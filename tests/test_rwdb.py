"""Guard against malformed files being treated as usable evidence."""
import io
import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from retraction_check import rwdb

ROOT = pathlib.Path(__file__).resolve().parent.parent
HEADER = "OriginalPaperDOI,OriginalPaperPubMedID,RetractionNature\n"


class TestDatabaseValidation(unittest.TestCase):
    def test_bad_database_does_not_clear_unresolved_pmid(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "rw.csv"
            for bad in ("wrong,header\nfoo,bar\n", HEADER, HEADER + ",0,Retraction\n",
                        HEADER + "10.1234/abc,12345678\n", HEADER + '"unterminated'):
                with self.subTest(bad=bad):
                    path.write_text(bad)
                    result = subprocess.run(
                        [sys.executable, "-m", "retraction_check", "-", "--format", "list",
                         "--offline", "--no-pubmed", "--no-cache", "--rw-db", str(path), "--json"],
                        cwd=ROOT, input="PMID:99999999\n", capture_output=True, text=True,
                    )
                    self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
                    report = json.loads(result.stdout)
                    self.assertEqual(report["summary"]["unchecked"], 1)
                    self.assertIn("could not read Retraction Watch", report["notes"][0])

    def test_valid_fixture_still_reports_retraction(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "rw.csv"
            path.write_text(HEADER + ",0,Retraction\n10.1234/abc,99999999,Retraction\n")
            result = subprocess.run(
                [sys.executable, "-m", "retraction_check", "-", "--format", "list",
                 "--offline", "--no-pubmed", "--no-cache", "--rw-db", str(path), "--json"],
                cwd=ROOT, input="PMID:99999999\n", capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertEqual(json.loads(result.stdout)["summary"]["retracted"], 1)

    def test_invalid_download_does_not_replace_last_good_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "rw.csv"
            original = (ROOT / "fixtures/retractionwatch-sample.csv").read_bytes()
            path.write_bytes(original)
            garbage = b"wrong,header\n" + b"foo,bar\n" * 140000
            with patch.object(rwdb.urllib.request, "urlopen",
                              side_effect=lambda *a, **kw: io.BytesIO(garbage)):
                with self.assertRaises(OSError):
                    rwdb.download(path, "synthetic@example.invalid")
            self.assertEqual(path.read_bytes(), original)
            self.assertFalse(path.with_suffix(".part").exists())


    def test_valid_download_replaces_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = pathlib.Path(directory) / "rw.csv"
            path.write_bytes(b"previous")
            payload = (HEADER + "10.1234/test,12345678,Retraction\n" * 34000).encode()
            self.assertGreater(len(payload), 1_000_000)
            with patch.object(rwdb.urllib.request, "urlopen",
                              side_effect=lambda *a, **kw: io.BytesIO(payload)):
                size, source = rwdb.download(path, "synthetic@example.invalid")
            self.assertEqual((size, source), (len(payload), rwdb.DOWNLOAD_URLS[0][0]))
            self.assertEqual(path.read_bytes(), payload)
            self.assertFalse(path.with_suffix(".part").exists())
