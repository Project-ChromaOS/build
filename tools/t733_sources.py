#!/usr/bin/env python3
"""Stage only the original inputs needed to compile the normal SM-T733 release."""
import argparse
import json
import re
from hashlib import file_digest
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryFile

ROOT = Path(__file__).resolve().parents[2]
BOARD = Path("device-samsung-gts7fewifi")
TOOLS = Path("toolchains")
DESCRIPTORS = (BOARD / "tools/sources.json", Path("UEFI-ChromaOS/uefi/gts7fewifi/sources.json"))
MODEM = Path("modem_pr/so/544_0_0.mbn")
SEED = Path("artifacts/output/linux/input")
RAW = Path("artifacts/tmp/pi5.raw")
BOOT = Path("artifacts/output/backup/boot.img")
MANIFEST = ROOT / "build/config/samsung-gts7fewifi-62.inputs.sha256"

SOURCE_MANIFEST = ROOT / "build/config/samsung-gts7fewifi-62.sources.sha256"
KCONFIG = Path("linux-chromaos/KernelSU/kernel/Kconfig")
KCONFIG_OUT = Path("artifacts/tmp/kernel/drivers/kernelsu/Kconfig")


def checksums(path):
    result = {}
    for line in path.read_text(encoding="ascii").splitlines():
        digest, name = line.split()
        rel = Path(name)
        if (not re.fullmatch("[0-9a-f]{64}", digest) or not rel.parts or
                rel.is_absolute() or ".." in rel.parts or rel in result):
            raise ValueError(f"Invalid input path in {path}: {name}")
        result[rel] = digest
    return result


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def verify(path, expected):
    if digest(path) != expected:
        raise ValueError(f"Checksum mismatch: {path}")


def git(repo, *args):
    return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()


def gitlink(repo, commit, name):
    entry = git(repo, "ls-tree", commit, "--", name).split()
    if len(entry) != 4 or entry[:2] != ["160000", "commit"] or entry[3] != name:
        raise ValueError(f"Missing gitlink {repo}/{name}")
    return entry[2]


def relative(name):
    path = Path(name)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise ValueError(f"Invalid source path: {name}")
    return path


def revisions(inputs):
    pins = {}
    for descriptor in DESCRIPTORS:
        for name, spec in json.loads(descriptor.read_text()).items():
            path = TOOLS / relative(name)
            rev = spec["commit"]
            if not re.fullmatch("[0-9a-f]{40}", rev) or path in pins:
                raise ValueError(f"Invalid source pin: {name}")
            subtree = relative(spec["subtree"]) if "subtree" in spec else None
            pins[path] = (rev, subtree)
            for parent, children in spec.get("submodules", {}).items():
                repo = path if parent == "." else path / relative(parent)
                for child in children:
                    sub = repo / relative(child)
                    pins[sub] = (gitlink(inputs / repo, pins[repo][0], child), None)
    for path, (rev, _) in pins.items():
        if git(inputs / path, "rev-parse", "--verify", rev + "^{commit}") != rev:
            raise ValueError(f"Missing {path} commit {rev}")
    return pins


def checkout(src, dest, rev):
    # An uninitialized submodule may already have an empty directory.
    if dest.is_symlink() or (dest.exists() and any(dest.iterdir())):
        raise ValueError(f"Refusing to overwrite {dest}")
    dest.mkdir(parents=True, exist_ok=True)
    git(dest, "init", "-q")
    git(dest, "fetch", "--quiet", "--no-tags", "--depth=1", str(src), rev)
    git(dest, "checkout", "--quiet", "--detach", rev)
    if git(dest, "rev-parse", "HEAD") != rev:
        raise ValueError(f"Unexpected revision in {dest}")


def export_tree(src, dest, rev, subtree):
    # Request the subtree itself. An Aloha sparse clone lacks other boards.
    dest.mkdir(parents=True)
    with TemporaryFile() as archive:
        subprocess.run(["git", "-C", src, "archive", f"{rev}:{subtree}"],
                       stdout=archive, check=True)
        archive.seek(0)
        subprocess.run(["tar", "-xf", "-", "-C", dest], stdin=archive, check=True)


def source_files():
    yield from checksums(SOURCE_MANIFEST).items()
    yield from checksums(Path("UEFI-ChromaOS/uefi/gts7fewifi/assets.sha256")).items()
    for name, expected in checksums(BOARD / "tools/gnss/arc-inputs.sha256").items():
        yield TOOLS / "gnss/arc-13" / name, expected


def stage_cache(inputs):
    # The unconditionally sourced Kconfig is read from O= first. No KSU
    # implementation, git submodule or edit to the kernel checkout is needed.
    for path, expected in source_files():
        if path == SEED / "trixie.tar.xz":
            continue  # seed.py reads its verified cache directly
        target = KCONFIG_OUT if path == KCONFIG else path
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as dst, (inputs / path).open("rb") as src:
            shutil.copyfileobj(src, dst)
        verify(target, expected)


def preflight(inputs, modem, audio):
    for base, manifest in ((BOARD, "tools/third-party.sha256"),
                           (Path("UEFI-ChromaOS/uefi/gts7fewifi"), "upstream.sha256"),
                           (Path("Mesa-Chromaos/ports/arc32"), "sources.sha256")):
        for path, expected in checksums(base / manifest).items():
            verify(base / path, expected)
    pins = revisions(inputs)
    release = checksums(MANIFEST)
    fw = BOARD / "firmware"
    verify(modem / MODEM, release[fw / "qcom/sm7325/samsung/gts7fewifi" / MODEM])
    for ext in ("bin", "wmfw"):
        name = "cs35l45-dsp1-spk-prot." + ext
        verify(audio / name, release[fw / "cirrus" / name])
    for path, expected in source_files():
        verify(inputs / path, expected)
    for path in (BOOT, RAW,
                 TOOLS / "host/usr/bin/qemu-system-aarch64", TOOLS / "host/usr/bin/qemu-system-x86_64",
                 TOOLS / "rust-arm64/usr/bin/bindgen", TOOLS / "mu-env/bin/python",
                 TOOLS / "arc-graphics/build-env/bin/meson", TOOLS / "arc-graphics/build-env/bin/ninja"):
        if not (inputs / path).is_file():
            raise FileNotFoundError(inputs / path)
    if (inputs / BOOT).stat().st_size != 96 * 1024**2:
        raise ValueError("Expected a private 96 MiB BOOT template")
    for path, expected in checksums(BOARD / "tools/linux/debian.sha256").items():
        verify(inputs / SEED / "archive" / path, expected)
    verify(inputs / RAW, release[RAW])
    return pins


def stage(inputs, pins):
    for rel in ("host", "mu-env", "rust-arm64", "arc-graphics/build-env"):
        target = TOOLS / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(inputs / target, target_is_directory=True)
    stage_cache(inputs)
    for path, (rev, subtree) in pins.items():
        print("Staging", path, rev, flush=True)
        if subtree:
            export_tree(inputs / path, path / subtree, rev, subtree)
        else:
            checkout(inputs / path, path, rev)


def report():
    """Validate fixed inputs and record newly built artifacts under workspace paths."""
    rows = []
    same = 0
    for source, expected in checksums(MANIFEST).items():
        target = source
        if source.parent == Path("artifacts/output/checkpoints/62/kernel"):
            target = BOARD / "kernel" / source.name
        elif source.parent == Path("artifacts/output/checkpoints/62/normal"):
            target = Path("artifacts/output/uefi") / source.name
        if not target.is_file() or not target.stat().st_size:
            raise ValueError(f"Missing release input: {target}")
        actual = digest(target)
        if actual == expected:
            same += 1
        elif (source == RAW or BOARD / "firmware" in source.parents
              or source.suffix == ".dtb" or source.name == "BootShim.bin"):
            raise ValueError(f"Fixed release input differs: {target}")
        else:
            print("Rebuilt with a different digest:", target)
        rows.append(f"{actual}  {target}\n")
    print(f"{same}/{len(rows)} inputs match the prepared release byte for byte")
    Path("artifacts/output/SM-T733-62.components.sha256").write_text("".join(rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "stage", "report"])
    parser.add_argument("inputs", nargs="?", type=Path)
    args = parser.parse_args()
    os.chdir(ROOT)
    os.environ.update(GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="file", GIT_TERMINAL_PROMPT="0")
    if args.action == "report":
        report()
        return
    if args.inputs is None:
        parser.error("provide a separate local input directory")
    inputs = args.inputs.resolve(strict=True)
    if args.action == "stage":
        for path in (TOOLS, Path("artifacts"), Path("records")):
            if path.exists() or path.is_symlink():
                raise ValueError(f"Use a fresh workspace, found {path}")
    modem = Path(os.environ.get("T733_MODEM_IMAGE", inputs / "artifacts/tmp/t733-modem/image"))
    audio = Path(os.environ.get("T733_VENDOR_AUDIO", inputs / "artifacts/tmp/vendor-sound"))
    pins = preflight(inputs, modem, audio)
    print("PASS SM-T733 source input preflight", flush=True)
    if args.action == "stage":
        stage(inputs, pins)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f"SM-T733 sources: {exc}")
