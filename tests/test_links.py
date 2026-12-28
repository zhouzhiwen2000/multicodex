import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import app


class FileLinks(unittest.TestCase):
    def test_relative_and_remote(self):
        cwd = Path.cwd()
        self.assertEqual(
            app.local_path("src/app.ts", "local", str(cwd)), cwd / "src/app.ts"
        )
        with self.assertRaises(ValueError):
            app.local_path("/tmp/report", "ssh:remote", str(cwd))
        with tempfile.TemporaryDirectory() as root:
            self.assertTrue(app.reveal_path("missing", "local", root))

    @unittest.skipUnless(os.name == "nt", "Windows Explorer")
    @patch.object(app.server, "distros", return_value=["Ubuntu"])
    def test_wsl_and_windows(self, _distros):
        def resolve(path):
            return app.local_path(path, "wsl:Ubuntu", "/home/test")

        self.assertEqual(resolve("/mnt/c/My Files"), Path("C:/My Files"))
        self.assertEqual(resolve("/C:/build"), Path("C:/build"))
        self.assertEqual(
            resolve("a.txt"), Path("//wsl.localhost/Ubuntu/home/test/a.txt")
        )
        with self.assertRaises(ValueError):
            resolve("//unknown/share")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.exe"
            path.touch()
            with patch("os.startfile") as start, patch("subprocess.Popen") as launch:
                self.assertEqual(app.reveal_path(folder, "windows", folder), "")
                start.assert_called_once_with(Path(folder), "explore")
                self.assertEqual(app.reveal_path(str(path), "windows", folder), "")
                self.assertIn('/select,"' + str(path) + '"', launch.call_args.args[0])
                start.assert_called_once()
