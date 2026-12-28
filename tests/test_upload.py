import base64
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import worker


class UploadTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.enterContext(patch.object(tempfile, "tempdir", tmp.name))

    def send(self, chunk=b"", offset=0, size=0, name="数据 1.bin", **extra):
        return worker.dispatch(
            dict(
                op="upload",
                chunk=base64.b64encode(chunk).decode(),
                offset=offset,
                size=size,
                name=name,
                **extra,
            )
        )

    def test_same_name_empty_file_and_binary_chunks(self):
        one = self.send(b"abc", size=6)
        two = self.send()
        self.assertTrue(worker.dispatch({"op": "activity"}))
        result = self.send(b"\x00\xff!", offset=3, **one)
        self.assertEqual(Path(result["path"]).read_bytes(), b"abc\x00\xff!")
        self.assertEqual(Path(two["path"]).read_bytes(), b"")
        self.assertEqual(Path(result["path"]).name, "数据 1.bin")
        self.assertFalse(worker.dispatch({"op": "activity"}))

    def test_reject_paths_and_discard_partial_uploads(self):
        for name in ["", "..", "../test", "C:temp", "/tmp/a", "a\\b", "a\nb"]:
            with self.assertRaises(ValueError):
                self.send(name=name)
        part = self.send(b"abc", size=4)
        with self.assertRaises(ValueError):
            self.send(b"d", offset=2, **part)
        with self.assertRaises(ValueError):
            self.send(b"d", offset=3, **part)
        part = self.send(b"x", size=2)
        self.send(cancel=True, **part)
        self.assertFalse(list(self.root.iterdir()))
