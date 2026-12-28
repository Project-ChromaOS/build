#!/usr/bin/env python3
"""Stage only the original inputs needed to compile the normal SM-T733 release."""
import argparse
import re
from hashlib import file_digest
import os
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[2]
BOARD = Path("device_samsung/gts7fewifi")
TOOLS = Path("toolchains")
MODEM = Path("modem_pr/so/544_0_0.mbn")
SEED = Path("artifacts/output/linux/input")
RAW = Path("artifacts/tmp/pi5.raw")
BOOT = Path("artifacts/output/backup/boot.img")
MANIFEST = ROOT / "build/config/samsung-gts7fewifi-62.inputs.sha256"

SOURCE_MANIFEST = ROOT / "build/config/samsung-gts7fewifi-62.sources.sha256"
VENDOR_MANIFEST = ROOT / "build/config/samsung-gts7fewifi-62.vendor.sha256"
KCONFIG = ROOT / "build/config/samsung-gts7fewifi-62.Kconfig"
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


def source_files():
    yield from checksums(SOURCE_MANIFEST).items()
    yield from checksums(VENDOR_MANIFEST).items()
    yield from checksums(Path("UEFI-ChromaOS/uefi/gts7fewifi/assets.sha256")).items()
    for name, expected in checksums(BOARD / "tools/gnss/arc-inputs.sha256").items():
        yield TOOLS / "gnss/arc-13" / name, expected


def stage_cache(inputs):
    # The unconditionally sourced Kconfig is read from O= first. No KSU
    # implementation, git submodule or edit to the kernel checkout is needed.
    KCONFIG_OUT.parent.mkdir(parents=True, exist_ok=True)
    with KCONFIG_OUT.open("xb") as output:
        output.write(KCONFIG.read_bytes())
    for path, expected in source_files():
        if path == SEED / "trixie.tar.xz":
            continue  # seed.py reads its verified cache directly
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as dst, (inputs / path).open("rb") as src:
            shutil.copyfileobj(src, dst)
        verify(path, expected)


def preflight(inputs, modem, audio):
    for base, manifest in ((BOARD, "tools/third-party.sha256"),
                           (Path("UEFI-ChromaOS/uefi/gts7fewifi"), "upstream.sha256"),
                           (Path("Mesa-Chromaos/ports/arc32"), "sources.sha256")):
        for path, expected in checksums(base / manifest).items():
            verify(base / path, expected)
    if not KCONFIG.is_file():
        raise FileNotFoundError(KCONFIG)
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


def stage(inputs):
    for rel in ("host", "mu-env", "rust-arm64", "arc-graphics/build-env"):
        target = TOOLS / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(inputs / target, target_is_directory=True)
    stage_cache(inputs)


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
    preflight(inputs, modem, audio)
    print("PASS SM-T733 source input preflight", flush=True)
    if args.action == "stage":
        stage(inputs)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        sys.exit(f"SM-T733 sources: {exc}")
