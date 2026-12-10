import sys
import unittest
from pathlib import Path

BUILD_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BUILD_ROOT / "lib"))

import chroma_meta  # noqa: E402


class TestChromaMetaBuild(unittest.TestCase):
    def test_repos_and_boards_parse(self):
        self.assertIn("xiaomi-piano", chroma_meta.list_boards())
        repos = chroma_meta.load_yaml(BUILD_ROOT / "config/repos.yaml")
        self.assertIn("ChromaOS", repos["core"])
        self.assertIn("firmware", repos["core"])
        boards = chroma_meta.list_boards(BUILD_ROOT)
        self.assertIn("xiaomi-piano", boards)
        self.assertNotIn("_template", boards)
        cfg = chroma_meta.load_board("xiaomi-piano", BUILD_ROOT)
        self.assertEqual(cfg["codename"], "piano")
        self.assertEqual(cfg["soc"], "sm8750")

    def test_plan_sync_and_image_commands(self):
        repos = chroma_meta.load_yaml(BUILD_ROOT / "config/repos.yaml")
        cfg = chroma_meta.load_board("xiaomi-piano", BUILD_ROOT)
        ws = Path("/tmp/ws")
        syncs = chroma_meta.plan_sync_commands(ws, cfg, repos)
        self.assertGreaterEqual(len(syncs), 6)

        fw_cmd = chroma_meta.plan_firmware_command(ws, cfg, "xiaomi-piano")
        self.assertIsNotNone(fw_cmd)
        self.assertIn("common/regulatory", fw_cmd)

        k_cmd = chroma_meta.plan_kernel_command(ws, cfg)
        self.assertIn("qcom/sm8750-xiaomi-piano-desktop.dtb", k_cmd)

        imgs = chroma_meta.plan_image_commands(
            ws, cfg, "xiaomi-piano", Path("/tmp/in.vmdk"), Path("/tmp/out")
        )
        self.assertEqual(len(imgs), 2)
        self.assertIn("--firmware-repo", imgs[1])


if __name__ == "__main__":
    unittest.main()
