#!/usr/bin/env python3
"""
Unified multi-device build orchestrator for Project ChromaOS.
Coordinates repo sync, shared firmware staging, kernel packaging, UEFI hints,
ChromaOS image construction, and offline verification.
"""

from __future__ import annotations

import argparse
import shlex
import subprocess
import sys
from pathlib import Path

BUILD_ROOT = Path(__file__).resolve().parent.parent


def load_yaml(path: Path) -> dict:
    import yaml  # type: ignore

    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a YAML mapping")
    return data


def list_boards(build_root: Path = BUILD_ROOT) -> list[str]:
    boards_dir = build_root / "boards"
    return sorted(p.stem for p in boards_dir.glob("*.yaml") if not p.name.startswith("_"))


def load_board(board: str, build_root: Path = BUILD_ROOT) -> dict:
    path = build_root / "boards" / f"{board}.yaml"
    if not path.is_file():
        avail = ", ".join(list_boards(build_root)) or "(none)"
        raise FileNotFoundError(f"Unknown board {board!r}. Available: {avail}")
    return load_yaml(path)


def plan_sync_commands(workspace: Path, board_cfg: dict, repos_cfg: dict) -> list[tuple[list[str], Path]]:
    cmds: list[tuple[list[str], Path]] = []
    entries = list(repos_cfg.get("core", {}).values())
    dev_repo = board_cfg.get("device_repo")
    if isinstance(dev_repo, dict) and dev_repo.get("url"):
        entries.append(dev_repo)

    for item in entries:
        target = workspace / item["dir"]
        branch = item.get("branch", "main")
        if (target / ".git").exists():
            cmds.append((["git", "-C", str(target), "pull", "--ff-only", "origin", branch], workspace))
        else:
            cmds.append((["git", "clone", "--depth", "1", "-b", branch, item["url"], str(target)], workspace))
    return cmds


def resolve_device_dir(workspace: Path, board_cfg: dict) -> Path:
    dev_repo = board_cfg["device_repo"]
    base = workspace / dev_repo["dir"]
    subdir = (dev_repo.get("subdir") or "").strip("/")
    return (base / subdir) if subdir else base


def plan_firmware_stage(workspace: Path, board_cfg: dict) -> tuple[list[str], Path] | None:
    script = board_cfg.get("firmware_stage")
    if not script:
        return None
    device = resolve_device_dir(workspace, board_cfg)
    return ["bash", str(device / script)], device


def plan_firmware_command(workspace: Path, board_cfg: dict, board: str) -> list[str] | None:
    fw_sets = board_cfg.get("firmware_sets") or []
    if not fw_sets:
        return None
    fw_repo = workspace / "firmware"
    dev_dir = resolve_device_dir(workspace, board_cfg)
    stage_out = BUILD_ROOT / "cache" / board / "firmware"
    cmd = [
        sys.executable,
        str(fw_repo / "tools/stage-firmware.py"),
        "--sets",
        *[str(s) for s in fw_sets],
        "--out",
        str(stage_out),
    ]
    manifest = dev_dir / "firmware/firmware.manifest"
    if manifest.is_file():
        cmd += ["--manifest", str(manifest)]
    return cmd


def plan_kernel_command(workspace: Path, board_cfg: dict) -> list[str]:
    kcfg = board_cfg["kernel"]
    k_repo = workspace / kcfg.get("repo", "linux-chromaos")
    dev_dir = resolve_device_dir(workspace, board_cfg)
    frags = " ".join(kcfg.get("fragments", []))
    cmd = [
        "bash",
        str(k_repo / "scripts/package-chroma.sh"),
        "--device-dir",
        str(dev_dir),
        "--dtb",
        kcfg["dtb"],
    ]
    if kcfg.get("defconfig"):
        cmd += ["--defconfig", kcfg["defconfig"]]
    if kcfg.get("out_dir"):
        cmd += ["--out-dir", str(workspace / kcfg["out_dir"])]
    if frags:
        cmd += ["--configs", frags]
    return cmd


def plan_image_commands(
    workspace: Path,
    board_cfg: dict,
    board: str,
    vmware: Path | None,
    out_dir: Path,
    mode: str | None = None,
    size_gb: int | None = None,
    linux_rootfs: Path | None = None,
    gzip_out: bool = True,
) -> list[list[str]]:
    if vmware is None:
        raise ValueError("--fydeos / FYDEOS=... is required for image / all tasks")

    chroma_repo = workspace / "ChromaOS"
    dev_dir = resolve_device_dir(workspace, board_cfg)
    cc_repo = workspace / "cros-container"
    fw_repo = workspace / "firmware"
    img_cfg = board_cfg.get("image", {})
    eff_mode = mode or img_cfg.get("default_mode", "loopback")
    eff_size = int(size_gb or img_cfg.get("default_size_gb", 20))

    build_cmd = [
        sys.executable,
        str(chroma_repo / "tools/chroma-build.py"),
        "--vmware",
        str(vmware),
        "--device",
        str(dev_dir),
        "--mode",
        eff_mode,
        "--size-gb",
        str(eff_size),
        "--cros-container",
        str(cc_repo),
        "--firmware-repo",
        str(fw_repo),
        "--out",
        str(out_dir),
    ]
    if img_cfg.get("allow_device_hooks") is True:
        build_cmd.append("--allow-device-hooks")
    if linux_rootfs:
        build_cmd += ["--linux-rootfs", str(linux_rootfs)]
    if gzip_out:
        build_cmd.append("--gzip")

    validate_cmd = [
        sys.executable,
        str(chroma_repo / "tools/validate-device.py"),
        "--device",
        str(dev_dir),
        "--strict-files",
    ]
    return [validate_cmd, build_cmd]


def plan_validate_commands(workspace: Path, board_cfg: dict) -> list[list[str]]:
    chroma_repo = workspace / "ChromaOS"
    dev_dir = resolve_device_dir(workspace, board_cfg)
    fw_repo = workspace / "firmware"
    cmds = [
        [
            sys.executable,
            str(chroma_repo / "tools/validate-device.py"),
            "--device",
            str(dev_dir),
            "--strict-files",
        ]
    ]
    fw_sets = board_cfg.get("firmware_sets") or []
    if fw_sets and fw_repo.is_dir():
        cmds.append([sys.executable, "-m", "unittest", "discover", "-s", str(fw_repo / "tests"), "-v"])
    return cmds


def plan_verify_command(workspace: Path, board_cfg: dict, out_dir: Path) -> list[str]:
    chroma_repo = workspace / "ChromaOS"
    cmd = [
        sys.executable,
        str(chroma_repo / "tools/verify-image.py"),
        "--release",
        str(out_dir),
        "--kver",
        board_cfg["kernel"]["version"],
    ]
    if board_cfg.get("image", {}).get("allow_device_hooks") is True:
        cmd += ["--device", str(resolve_device_dir(workspace, board_cfg)), "--allow-device-hooks"]
    return cmd


def plan_chromebookos_commands(
    workspace: Path,
    board_cfg: dict,
    recovery: Path | None,
    out_dir: Path,
) -> list[list[str]]:
    chroma_repo = workspace / "ChromaOS"
    cb_dir = chroma_repo / "chromebookos"
    cmds: list[list[str]] = []
    if recovery is not None:
        cmds.append(["bash", str(cb_dir / "prepare_chromebookos.sh"), str(recovery), str(out_dir)])
    cmds.append(["bash", str(cb_dir / "update_overlays_and_initrd.sh"), str(out_dir)])
    return cmds


def _run_cmd(cmd: list[str], cwd: Path, dry_run: bool) -> None:
    print("+", " ".join(shlex.quote(c) for c in cmd), flush=True)
    if not dry_run:
        subprocess.run(cmd, cwd=str(cwd), check=True)


def create_board_scaffold(
    workspace: Path,
    vendor: str,
    codename: str,
    soc: str,
    gpu_profile: str = "generic-drm",
    kver: str = "7.4.0-chroma",
    build_root: Path = BUILD_ROOT,
    dry_run: bool = False,
) -> Path:
    import yaml  # type: ignore

    vendor_slug = vendor.strip().lower()
    codename_slug = codename.strip().lower()
    board_slug = f"{vendor_slug}-{codename_slug}"
    repo_name = f"device_{vendor_slug}"
    dev_dir = workspace / repo_name / codename_slug
    chroma_repo = workspace / "ChromaOS"
    cmd = [
        sys.executable,
        str(chroma_repo / "tools/new-device.py"),
        "--vendor",
        vendor,
        "--codename",
        codename,
        "--soc",
        soc,
        "--gpu-profile",
        gpu_profile,
        "--kver",
        kver,
        "--out",
        str(dev_dir),
    ]
    _run_cmd(cmd, chroma_repo if chroma_repo.is_dir() else workspace, dry_run)

    board_yaml = build_root / "boards" / f"{board_slug}.yaml"
    recipe = {
        "board": board_slug,
        "name": f"{vendor.strip().title()} {codename.strip()}",
        "vendor": vendor_slug,
        "codename": codename_slug,
        "soc": soc.strip().lower(),
        "device_repo": {
            "url": f"https://github.com/Project-ChromaOS/{repo_name}.git",
            "branch": "main",
            "dir": repo_name,
            "subdir": codename_slug,
        },
        "kernel": {
            "repo": "linux-chromaos",
            "branch": "main",
            "version": kver,
            "dtb": f"qcom/{soc.strip().lower()}-{board_slug}.dtb",
            "fragments": [],
        },
        "uefi": {
            "repo": "UEFI-ChromaOS",
            "branch": "main",
            "type": "systemd-boot",
            "artifact_hint": "uefi.img",
        },
        "firmware_sets": ["common/regulatory"],
        "image": {"default_mode": "loopback", "default_size_gb": 20},
    }
    if not dry_run:
        board_yaml.parent.mkdir(parents=True, exist_ok=True)
        board_yaml.write_text(yaml.safe_dump(recipe, sort_keys=False), encoding="utf-8")
        print(f"[PASS] Registered board recipe at {board_yaml}")
    else:
        print(f"+ write {board_yaml}")
    return board_yaml


def main() -> int:
    ap = argparse.ArgumentParser(description="Project ChromaOS multi-device build orchestrator")
    ap.add_argument("--list-boards", action="store_true")
    ap.add_argument("--board", help="Board config name under boards/<board>.yaml")
    ap.add_argument("--task", default="image", choices=("sync", "validate", "new-board", "firmware", "kernel", "uefi", "image", "chromebookos", "verify", "all"))
    ap.add_argument("--workspace", type=Path, default=BUILD_ROOT.parent)
    ap.add_argument("--vmware", "--fydeos", type=Path)
    ap.add_argument("--recovery", type=Path)
    ap.add_argument("--linux-rootfs", type=Path)
    ap.add_argument("--mode", choices=("loopback", "raw", "both"))
    ap.add_argument("--size-gb", type=int)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--vendor")
    ap.add_argument("--codename")
    ap.add_argument("--soc")
    ap.add_argument("--gpu-profile", default="generic-drm")
    ap.add_argument("--kver", default="7.4.0-chroma")
    ap.add_argument("--no-gzip", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if args.list_boards:
        for b in list_boards():
            cfg = load_board(b)
            print(f"{b:16s}  {cfg.get('name', b)} ({cfg.get('soc', '?')})")
        return 0

    workspace = args.workspace.resolve()
    if args.task == "new-board":
        if not (args.vendor and args.codename and args.soc):
            ap.error("TASK=new-board requires --vendor, --codename, and --soc")
        create_board_scaffold(
            workspace=workspace,
            vendor=args.vendor,
            codename=args.codename,
            soc=args.soc,
            gpu_profile=args.gpu_profile,
            kver=args.kver,
            dry_run=args.dry_run,
        )
        return 0

    if not args.board:
        ap.error("--board / BOARD=... is required (or pass --list-boards)")

    repos_cfg = load_yaml(BUILD_ROOT / "config/repos.yaml")
    board_cfg = load_board(args.board)
    out_dir = (args.out or (BUILD_ROOT / "output" / args.board)).resolve()

    if args.task == "sync":
        for cmd, cwd in plan_sync_commands(workspace, board_cfg, repos_cfg):
            _run_cmd(cmd, cwd, args.dry_run)
        return 0

    if args.task in ("firmware", "all"):
        stage = plan_firmware_stage(workspace, board_cfg)
        if stage:
            _run_cmd(*stage, args.dry_run)
        fw_cmd = plan_firmware_command(workspace, board_cfg, args.board)
        if fw_cmd:
            _run_cmd(fw_cmd, workspace, args.dry_run)

    if args.task in ("kernel", "all"):
        k_cmd = plan_kernel_command(workspace, board_cfg)
        k_repo = workspace / board_cfg["kernel"].get("repo", "linux-chromaos")
        _run_cmd(k_cmd, k_repo if k_repo.is_dir() else workspace, args.dry_run)

    if args.task in ("validate", "all"):
        for cmd in plan_validate_commands(workspace, board_cfg):
            _run_cmd(cmd, workspace, args.dry_run)

    uefi_cfg = board_cfg.get("uefi") or {}
    uefi_dir = workspace / uefi_cfg.get("repo", "UEFI-ChromaOS")
    if args.task in ("uefi", "all"):
        print(
            f"[INFO] UEFI source: {uefi_dir} (type={uefi_cfg.get('type', 'unknown')}, "
            f"artifact={uefi_cfg.get('artifact_hint', 'uefi')})"
        )
        if uefi_cfg.get("build_script"):
            build_args = uefi_cfg.get("build_args", [])
            if not isinstance(build_args, list) or not all(isinstance(arg, str) for arg in build_args):
                raise ValueError("uefi.build_args must be a list of strings")
            _run_cmd(["bash", str(uefi_dir / uefi_cfg["build_script"]), *build_args], uefi_dir, args.dry_run)
        elif uefi_dir.is_dir() and (uefi_dir / "tools/setup-deps.sh").is_file():
            print(f"[INFO] To rebuild Visor/Mu-Silicium ZIPs run GitHub Actions in {uefi_dir} or docker build inside it.")

    if args.task in ("image", "all"):
        cmds = plan_image_commands(
            workspace=workspace,
            board_cfg=board_cfg,
            board=args.board,
            # The image tools run from the sibling ChromaOS checkout.
            vmware=args.vmware.resolve() if args.vmware else None,
            out_dir=out_dir,
            mode=args.mode,
            size_gb=args.size_gb,
            linux_rootfs=args.linux_rootfs.resolve() if args.linux_rootfs else None,
            gzip_out=not args.no_gzip,
        )
        for cmd in cmds:
            _run_cmd(cmd, workspace / "ChromaOS", args.dry_run)

    if args.task == "chromebookos":
        for cmd in plan_chromebookos_commands(
            workspace=workspace,
            board_cfg=board_cfg,
            recovery=args.recovery,
            out_dir=out_dir,
        ):
            _run_cmd(cmd, workspace / "ChromaOS", args.dry_run)
        return 0

    if args.task in ("verify", "all"):
        v_cmd = plan_verify_command(workspace, board_cfg, out_dir)
        _run_cmd(v_cmd, workspace / "ChromaOS", args.dry_run)

    if args.task == "all" and uefi_cfg.get("pack_script"):
        _run_cmd(["bash", str(uefi_dir / uefi_cfg["pack_script"])], uefi_dir, args.dry_run)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
