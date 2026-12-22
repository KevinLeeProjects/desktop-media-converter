import json
import tempfile
import unittest
from pathlib import Path

import engine


class ConversionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def test_signature_takes_precedence(self):
        sample = self.folder / "wrong.jpg"
        sample.write_bytes(b"\x89PNG\r\n\x1a\n" + bytes(64))
        self.assertEqual(engine.detect(sample).key, "png")

    def test_no_clobber(self):
        for name in ("photo.png", "photo (1).png"):
            (self.folder / name).touch()
        self.assertEqual(engine.unique_path(self.folder / "photo.png").name, "photo (2).png")

    def test_csv_quoted_comma(self):
        sample = self.folder / "sample.csv"
        sample.write_text('city,country\n"Los Angeles, CA",USA\n', encoding="utf8")
        output, = engine.convert(sample, "csv", "json")
        self.assertEqual(json.loads(output.read_text(encoding="utf-8-sig"))[0]["city"], "Los Angeles, CA")
