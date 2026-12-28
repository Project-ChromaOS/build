"""Use small local Git repositories. No network, KVM or device needed."""
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

location = Path(__file__).resolve().parents[1] / "tools" / "t733.py"
spec = importlib.util.spec_from_file_location("t733", location)
t733 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(t733)


class LockedSources(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.ws = root / "checkout"
        self.origin = root / "mirrors"
        self.repo = self.origin / "demo"
        self.repo.mkdir(parents=True)
        t733.git(self.repo, "init", "-q")
        self.pins = {"demo": self.commit("one")}
        self.commit("two")
        replace = patch.object(t733, "REPOS", ("demo",))
        replace.start()
        self.addCleanup(replace.stop)

    def commit(self, content):
        (self.repo / "file").write_text(content)
        t733.git(self.repo, "add", "file")
        t733.git(self.repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-qm", content)
        return t733.git(self.repo, "rev-parse", "HEAD")

    def test_exact_revision_and_offline_check(self):
        t733.sync(self.ws, self.pins, str(self.origin))
        self.assertEqual((self.ws / "demo/file").read_text(), "one")
        t733.sync(self.ws, self.pins)

    def test_dirty_tree_preserved(self):
        t733.sync(self.ws, self.pins, str(self.origin))
        f = self.ws / "demo/file"
        f.write_text("do not overwrite")
        with self.assertRaises(ValueError):
            t733.sync(self.ws, self.pins, str(self.origin))
        self.assertEqual(f.read_text(), "do not overwrite")

    def test_wrong_commit_preserved(self):
        t733.sync(self.ws, self.pins, str(self.origin))
        with self.assertRaises(ValueError):
            t733.sync(self.ws, {"demo": "0" * 40}, str(self.origin))
        self.assertEqual(t733.git(self.ws / "demo", "rev-parse", "HEAD"), self.pins["demo"])

    def test_invalid_or_missing(self):
        for pins in ({}, {"demo": "main"}, self.pins):
            with self.assertRaises(ValueError):
                t733.sync(self.ws, pins)
        self.assertFalse(self.ws.exists())

    def test_symlink_refused(self):
        self.ws.mkdir()
        (self.ws / "demo").symlink_to(self.repo)
        with self.assertRaises(ValueError):
            t733.sync(self.ws, {"demo": t733.git(self.repo, "rev-parse", "HEAD")})

    def test_failed_fetch_does_not_publish(self):
        with self.assertRaises(subprocess.CalledProcessError):
            t733.sync(self.ws, {"demo": "0" * 40}, str(self.origin))
        self.assertEqual(list(self.ws.iterdir()), [])


class ReleaseLock(unittest.TestCase):
    def test_full_set(self):
        lock = json.loads(t733.LOCK.read_text())
        expected = {"ChromaOS", "UEFI-ChromaOS", "linux-chromaos", "cros-container",
                    "device-samsung-gts7fewifi", "firmware", "docs", "Mesa-Chromaos"}
        self.assertEqual(set(lock), expected)
        self.assertCountEqual(t733.REPOS, expected)
        for revision in lock.values():
            self.assertRegex(revision, "^[0-9a-f]{40}$")
