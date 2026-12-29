import subprocess
import sys
import tempfile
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

    def test_resolve_device_dir_subdir_and_legacy(self):
        ws = Path("/tmp/ws")
        cfg = chroma_meta.load_board("xiaomi-piano", BUILD_ROOT)
        self.assertEqual(chroma_meta.resolve_device_dir(ws, cfg), ws / "device_xiaomi" / "piano")

        legacy_cfg = {
            "device_repo": {
                "url": "https://github.com/example/device-legacy-board.git",
                "branch": "main",
                "dir": "device-legacy-board",
            }
        }
        self.assertEqual(chroma_meta.resolve_device_dir(ws, legacy_cfg), ws / "device-legacy-board")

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
        self.assertIn("/tmp/ws/device_xiaomi/piano", k_cmd)

        imgs = chroma_meta.plan_image_commands(
            ws, cfg, "xiaomi-piano", Path("/tmp/in.vmdk"), Path("/tmp/out")
        )
        self.assertEqual(len(imgs), 2)
        self.assertIn("--firmware-repo", imgs[1])
        self.assertNotIn("--allow-device-hooks", imgs[1])
        self.assertNotIn("--device", chroma_meta.plan_verify_command(ws, cfg, Path("/tmp/out")))
        self.assertIn("/tmp/ws/device_xiaomi/piano", imgs[0])
        self.assertIn("/tmp/ws/device_xiaomi/piano", imgs[1])

        self.assertIn("chromebookos", cfg)
        cb_cmds = chroma_meta.plan_chromebookos_commands(
            ws, cfg, Path("/tmp/recovery.bin"), Path("/tmp/out")
        )
        self.assertEqual(len(cb_cmds), 2)
        self.assertTrue(cb_cmds[0][1].endswith("prepare_chromebookos.sh"))
        self.assertTrue(cb_cmds[1][1].endswith("update_overlays_and_initrd.sh"))
        self.assertEqual(cb_cmds[1][2], "/tmp/out")

    def test_gts7fewifi_kernel(self):
        board = chroma_meta.load_board("samsung-gts7fewifi")
        command = chroma_meta.plan_kernel_command(Path("/tmp/ws"), board)
        self.assertEqual(command[command.index("--defconfig") + 1], "gts7fewifi_defconfig")
        self.assertIn("qcom/sm7325-samsung-gts7fewifi.dtb", command)
        self.assertIn("chromaos-fydeos.config gts7fewifi.config", command)
        self.assertIn("/tmp/ws/artifacts/tmp/kernel", command)
        expected = "/tmp/ws/device_samsung/gts7fewifi"
        self.assertIn(expected, command)
        verify = chroma_meta.plan_verify_command(Path("/tmp/ws"), board, Path("/tmp/out"))
        self.assertEqual(verify[verify.index("--device") + 1], expected)
        self.assertIn(expected, chroma_meta.plan_validate_commands(Path("/tmp/ws"), board)[0])

    def test_firmware_and_verify_use_configured_device_directory(self):
        ws = Path("/tmp/workspace")
        cfg = chroma_meta.load_board("samsung-gts7fewifi")
        for subdir in ("", "vendor/example"):
            with self.subTest(subdir=subdir):
                cfg["device_repo"].update(dir="custom", subdir=subdir)
                expected = ws / "custom" / subdir
                cmd, cwd = chroma_meta.plan_firmware_stage(ws, cfg)
                self.assertEqual(cwd, expected)
                self.assertEqual(cmd, ["bash", str(expected / "stage-firmware.sh")])
                verify = chroma_meta.plan_verify_command(ws, cfg, ws / "out")
                self.assertEqual(verify[verify.index("--device") + 1], str(expected))
        self.assertIsNone(chroma_meta.plan_firmware_stage(ws, chroma_meta.load_board("xiaomi-piano")))

    def test_gts7fewifi_autoboot(self):
        def dry_run(task):
            return subprocess.check_output([
                "bash", str(BUILD_ROOT / "compile.sh"), "--board", "samsung-gts7fewifi",
                "--task", task, "--dry-run", "--fydeos", "/tmp/pi5.raw",
            ], text=True)

        all_steps = dry_run("all")
        self.assertIn("uefi/gts7fewifi/build.sh --autoboot", all_steps)
        self.assertLess(all_steps.index("verify-image.py"), all_steps.index("uefi/gts7fewifi/pack.sh"))
        self.assertNotIn("install-boot.sh", all_steps)
        self.assertNotIn("--probe", all_steps)
        firmware = dry_run("uefi")
        self.assertIn("uefi/gts7fewifi/build.sh --autoboot", firmware)
        self.assertNotIn("pack.sh", firmware)
        self.assertNotIn("pack.sh", dry_run("verify"))
        self.assertEqual(all_steps.count("--allow-device-hooks"), 2)
        self.assertIn("--device", dry_run("verify"))
        self.assertIn("--allow-device-hooks", dry_run("verify"))

    def test_relative_inputs_from_workspace(self):
        with tempfile.TemporaryDirectory() as td:
            command = subprocess.check_output([
                "bash", str(BUILD_ROOT / "compile.sh"), "--board", "samsung-gts7fewifi",
                "--task", "image", "--dry-run", "--fydeos", "artifacts/tmp/pi5.raw",
                "--linux-rootfs", "artifacts/tmp/linux.tar",
            ], cwd=td, text=True)
            self.assertIn(f"--vmware {Path(td).resolve()}/artifacts/tmp/pi5.raw", command)
            self.assertIn(f"--linux-rootfs {Path(td).resolve()}/artifacts/tmp/linux.tar", command)

    def test_create_board_scaffold(self):
        ws = BUILD_ROOT.parent
        if not (ws / "ChromaOS/tools/new-device.py").is_file():
            self.skipTest("Sibling ChromaOS checkout not present")
        with tempfile.TemporaryDirectory() as td:
            tmp_ws = Path(td)
            # Symlink ChromaOS so new-device.py runs into tmp_ws/device_<vendor>/<codename>
            (tmp_ws / "ChromaOS").symlink_to(ws / "ChromaOS")
            board_yaml = chroma_meta.create_board_scaffold(
                workspace=tmp_ws,
                vendor="demo",
                codename="pad",
                soc="sm8550",
                build_root=tmp_ws,
            )
            self.assertTrue(board_yaml.is_file())
            self.assertTrue((tmp_ws / "device_demo/pad/device.yaml").is_file())
            loaded = chroma_meta.load_board("demo-pad", tmp_ws)
            self.assertEqual(loaded["soc"], "sm8550")
            self.assertEqual(loaded["device_repo"]["dir"], "device_demo")
            self.assertEqual(loaded["device_repo"]["subdir"], "pad")


if __name__ == "__main__":
    unittest.main()
