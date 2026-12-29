import tempfile
import unittest
from pathlib import Path

from worker import dispatch


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()

    def test_browse_create_and_reopen(self):
        name = "测试 Project"
        folder = self.root / name
        (self.root / "notes.txt").touch()
        (self.root / ".hidden").mkdir()
        create = dict(op="createProject", path=str(self.root), name=name)
        self.assertEqual(dispatch(create), str(folder))
        listing = dispatch(dict(op="projectFolders", path=str(self.root)))
        self.assertEqual(listing["folders"], [name])
        self.assertEqual(listing["parent"], str(self.root.parent))
        marker = folder / "keep"
        marker.write_text("untouched")
        with self.assertRaises(ValueError):
            dispatch(create)
        self.assertEqual(dispatch(dict(op="openProject", path=str(folder))), str(folder))
        self.assertEqual(marker.read_text(), "untouched")

    def test_requires_existing_parent_and_single_name(self):
        for name in ("", ".", "..", "a/b", "a\\b", "../escape", "C:test", " /", "x "):
            with self.assertRaises(ValueError):
                dispatch(dict(op="createProject", path=str(self.root), name=name))
        for path in ("", "relative", str(self.root / "missing")):
            with self.assertRaises(ValueError):
                dispatch(dict(op="createProject", path=path, name="child"))
        self.assertEqual(list(self.root.iterdir()), [])
