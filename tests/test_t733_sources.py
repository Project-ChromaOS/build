"""Offline checks for SM-T733 release staging."""
from contextlib import chdir
import importlib.util
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

path = Path(__file__).resolve().parents[1] / "tools/t733_sources.py"
spec = importlib.util.spec_from_file_location("sources", path)
src = importlib.util.module_from_spec(spec)
spec.loader.exec_module(src)


class Inputs(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def test_no_staged_blobs(self):
        pins = src.checksums(src.SOURCE_MANIFEST)
        self.assertTrue(src.KCONFIG.is_file())
        self.assertFalse(set(pins).intersection(src.checksums(src.MANIFEST)))
        self.assertFalse(any("checkpoints" in p.parts or "backup" in p.parts for p in pins))
        self.assertFalse(any("KernelSU" in p.parts for p in pins))

    def test_reject_untrusted_paths(self):
        path = self.root / "manifest"
        digest = "0" * 64
        for name in ("../file", "/file", "d/../file", ".", "file\n" + digest + " file"):
            path.write_text(digest + " " + name)
            with self.assertRaises(ValueError):
                src.checksums(path)

    def test_reject_invalid_digests(self):
        path = self.root / "manifest"
        for value in ("short", "Z" * 64, "0" * 65):
            path.write_text(value + " file")
            with self.assertRaises(ValueError):
                src.checksums(path)

    def test_only_copy_kconfig_to_output(self):
        output = self.root / "out/drivers/kernelsu/Kconfig"
        with patch.object(src, "KCONFIG_OUT", output), patch.object(src, "source_files", return_value=[]):
            src.stage_cache(self.root)
            self.assertEqual(output.read_bytes(), src.KCONFIG.read_bytes())
            self.assertIn("default n", output.read_text())
            with self.assertRaises(FileExistsError):
                src.stage_cache(self.root)

    def test_reject_changed_input(self):
        f = self.root / "test"
        f.write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "Checksum mismatch"):
            src.verify(f, "0" * 64)

    def test_stage_plain_vendor_file(self):
        source = self.root / "inputs"
        source.mkdir()
        (source / "file").write_bytes(b"firmware")
        output = self.root / "output"
        with patch.object(src, "KCONFIG_OUT", output / "Kconfig"), \
                patch.object(src, "source_files", return_value=[(Path("file"), sha256(b"firmware").hexdigest())]):
            output.mkdir()
            with chdir(output):
                src.stage_cache(source)
            self.assertEqual((output / "file").read_bytes(), b"firmware")
            with chdir(output), self.assertRaises(FileExistsError):
                src.stage_cache(source)

    def test_vendor_manifest_is_board_specific(self):
        files = src.checksums(src.VENDOR_MANIFEST)
        self.assertEqual(len(files), 274)
        for name in files:
            self.assertIn(name.parts[:2], (("toolchains", "aloha"),
                                          ("toolchains", "linux-samsung-gts7fewifi-uefi")))
            self.assertNotIn(".git", name.parts)
        self.assertFalse(any(p.suffix in (".c", ".h", ".cpp") for p in files))
