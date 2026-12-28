"""Offline checks for SM-T733 release staging."""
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
        self.assertIn(src.KCONFIG, pins)
        self.assertFalse(set(pins).intersection(src.checksums(src.MANIFEST)))
        self.assertFalse(any("checkpoints" in p.parts or "backup" in p.parts for p in pins))
        self.assertEqual([p for p in pins if "KernelSU" in p.parts], [src.KCONFIG])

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
        source = self.root / src.KCONFIG
        source.parent.mkdir(parents=True)
        source.write_bytes(b"config TEST\n")
        output = self.root / "out/drivers/kernelsu/Kconfig"
        files = [(src.KCONFIG, sha256(source.read_bytes()).hexdigest())]
        with patch.object(src, "KCONFIG_OUT", output), patch.object(src, "source_files", return_value=files):
            src.stage_cache(self.root)
            self.assertEqual(output.read_bytes(), source.read_bytes())
            with self.assertRaises(FileExistsError):
                src.stage_cache(self.root)

    def test_reject_changed_input(self):
        f = self.root / "test"
        f.write_bytes(b"bad")
        with self.assertRaisesRegex(ValueError, "Checksum mismatch"):
            src.verify(f, "0" * 64)

    def test_refuse_checkout_over_symlink(self):
        path = self.root / "dest"
        path.symlink_to(self.root / "missing")
        with self.assertRaises(ValueError):
            src.checkout(self.root, path, "0" * 40)
