import os
import subprocess
import sys
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "check_no_data.py")


class CheckNoDataTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.git("init", "-q")
        self.commit("main.py", b"print('Moss Hollow')\n")

    def git(self, *args):
        me = ["-c", "user.name=Test", "-c", "user.email=test@example.org", "-c", "commit.gpgsign=false"]
        subprocess.run(["git", "-C", self.folder, *me, *args], check=True, capture_output=True)

    def commit(self, path, content):
        os.makedirs(os.path.dirname(os.path.join(self.folder, path)), exist_ok=True)
        with open(os.path.join(self.folder, path), "wb") as f:
            f.write(content)
        self.git("add", "-A")
        self.git("commit", "-qm", "x")

    def check(self):
        done = subprocess.run([sys.executable, SCRIPT], cwd=self.folder, capture_output=True, text=True)
        return done.returncode, done.stdout + done.stderr

    def test_a_program_is_fine(self):
        self.assertEqual(self.check()[0], 0)

    def test_what_is_refused(self):
        lines = b"".join(b'{"card": "en/moss1-%03d", "market": 25}\n' % n for n in range(50))
        for path, content in {"a.webp": b"x", "cards.json": b"{}", "a.txt": b"\x89PNG....", "b.txt": b"a" * 100_001, "c.txt": lines, "d.py": b"\0\0"}.items():
            with self.subTest(path):
                self.setUp()
                self.commit(path, content)
                code, text = self.check()
                self.assertEqual(code, 1, text)
                self.assertIn(path, text)

    def test_the_settings_of_renovate_are_fine_while_they_are_small(self):
        self.commit("renovate.json", b'{"extends": []}\n')
        self.assertEqual(self.check()[0], 0)
        for path, content in {"renovate.json": b" " * 5_001, "tests/renovate.json": b"{}", "renovate.json5.json": b"{}", "my-renovate.json": b"{}"}.items():
            with self.subTest(path):
                self.setUp()
                self.commit(path, content)
                code, text = self.check()
                self.assertEqual(code, 1, text)
                self.assertIn(path, text)

    def test_a_file_that_was_deleted_again_is_still_there(self):
        self.commit("prices.csv", b"en/moss1-001,25\n")
        os.remove(os.path.join(self.folder, "prices.csv"))
        self.commit("main.py", b"print('Fernling')\n")
        self.assertEqual(self.check()[0], 1)


if __name__ == "__main__":
    unittest.main()
