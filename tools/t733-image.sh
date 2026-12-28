#!/bin/bash
# Rebuild the normal SM-T733 image in a dedicated checkout. No device access.
set -euo pipefail
umask 022
cd "$(dirname "$0")/../.."
from_source=0
if [[ ${1:-} == --from-source ]]; then from_source=1; shift; fi
[[ $# == 1 ]] || { echo 'Usage: bash build/tools/t733-image.sh [--from-source] /absolute/input/path' >&2; exit 2; }
inputs=$(realpath -e "$1")
[[ $inputs != "$PWD" && -f build/config/samsung-gts7fewifi-62.json ]]
export PYTHONDONTWRITEBYTECODE=1
python3 -IB build/tools/t733.py check
B=device-samsung-gts7fewifi
for path in artifacts toolchains records "$B"/{kernel,firmware,arc32}; do
    if [[ -e $path || -L $path ]]; then echo "Use a fresh workspace, found $path" >&2; exit 1; fi
done
# Ignored overlays also enter the image and could redirect or contaminate staging.
if [[ -n $(git -C "$B" ls-files --others) ]]; then
    echo "Use a new $B checkout without ignored files" >&2
    exit 1
fi
[[ -r /dev/kvm && -w /dev/kvm && -r /usr/lib/modules/$(uname -r)/vmlinuz ]]
[[ -x $inputs/toolchains/host/usr/bin/qemu-system-x86_64 ]]
[[ -f $inputs/artifacts/output/backup/boot.img ]]
manifest=$PWD/build/config/samsung-gts7fewifi-62.inputs.sha256
if (( from_source )); then
    export T733_MODEM_IMAGE=${T733_MODEM_IMAGE:-$inputs/artifacts/tmp/t733-modem/image}
    export T733_VENDOR_AUDIO=${T733_VENDOR_AUDIO:-$inputs/artifacts/tmp/vendor-sound}
    python3 -IB build/tools/t733_sources.py stage "$inputs"
else
    (cd "$inputs" && sha256sum --quiet -c "$manifest")
    mkdir toolchains
    ln -s "$inputs/toolchains/host" toolchains/host
fi
mkdir -p artifacts/tmp/boot artifacts/output/{backup,uefi} records/progress
if [[ -d "$inputs/toolchains/squash" ]]; then
    # The KVM guest sees /source but cannot resolve a host-side cache link.
    cp -aH --reflink=auto "$inputs/toolchains/squash" toolchains/
fi
ln -s "$inputs/artifacts/tmp/pi5.raw" artifacts/tmp/pi5.raw
grep '  artifacts/tmp/pi5\.raw$' "$manifest" > records/progress/pi5-raw.sha256
# The original boot template stays on its owner's machine.
ln -s "$inputs/artifacts/output/backup/boot.img" artifacts/output/backup/boot.img
unpack_bootimg --boot_img artifacts/output/backup/boot.img --out artifacts/tmp/boot >/dev/null

if (( from_source )); then
    # Ignore development overrides that can select old outputs or external caches.
    unset GNSS_CACHE ARC_GNSS_CACHE ARC_GNSS_TEST HEXAGONRPC_DIR T733_UEFI_OUT ANDROID_SYSTEM_IMAGE
    export UNSQUASHFS=$PWD/toolchains/squash/usr/bin/unsquashfs
    if [[ ! -x $UNSQUASHFS ]]; then UNSQUASHFS=$(command -v unsquashfs); fi
    export GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL=file
    bash "$B/stage-firmware.sh"
    grep "  $B/firmware/" "$manifest" | sha256sum --strict --quiet -c -
    mkdir -p artifacts/tmp/root-pi5/opt/google/containers/android
    system=opt/google/containers/android/system.raw.img
    debugfs -R "dump /$system artifacts/tmp/root-pi5/$system" 'artifacts/tmp/pi5.raw?offset=3068133376'
    python3 -IB "$B/tools/linux/seed.py" --cache "$inputs/artifacts/output/linux/input" --offline --verify-inputs
    bash "$B/tools/gnss/build.sh"
    bash "$B/tools/gnss/build-arc.sh" artifacts/output/gnss
    bash "$B/tools/sensors/build.sh"
    bash "$B/tools/camera/build.sh"
    bash build/compile.sh BOARD=samsung-gts7fewifi TASK=uefi
    bash "$B/tools/build-arc32.sh"
    (cd "$B/arc32" && sha256sum --strict -c SHA256SUMS)
    (
        source "$B/tools/arm64-env.sh"
        export KBUILD_BUILD_USER=builder KBUILD_BUILD_HOST=sm-t733 LC_ALL=C
        export KBUILD_BUILD_TIMESTAMP="2026-12-28 00:00:00 UTC" KBUILD_BUILD_VERSION=1
        bash build/compile.sh BOARD=samsung-gts7fewifi TASK=kernel
        grep -Fx '7.4.0-gts7fewifi-chromaos' artifacts/tmp/kernel/include/config/kernel.release
        grep -Fx 'CONFIG_ANDROID_BINDER_IPC_RUST=y' artifacts/tmp/kernel/.config
        grep -Fx '# CONFIG_KSU is not set' artifacts/tmp/kernel/.config
        grep -Fx 'CONFIG_USBFS_LEASE=y' artifacts/tmp/kernel/.config
        # Also reject extra compiled files in the Kconfig-only directory.
        [[ -z $(find artifacts/tmp/kernel/drivers/kernelsu -type f ! -name Kconfig -print -quit) ]]
        echo 'f8f30c049f9b196a211c799b95dedd7ea49ac5c878fea8086eededbd91fc2d8b  artifacts/tmp/kernel/.config' |
            sha256sum -c -
        tar --zstd -tf "$B/kernel/modules.tar.zst" | grep -E '\.ko(\..*)?$' | LC_ALL=C sort \
            > artifacts/output/SM-T733-62.modules
        echo 'fc7caae99c296242e74d5029dc55e3432e5aaa456ba900040a9001eff628682d  artifacts/output/SM-T733-62.modules' |
            sha256sum -c -
    )
    python3 -IB "$B/tools/linux/seed.py" --cache "$inputs/artifacts/output/linux/input" --offline
    (cd artifacts/output/linux/usb && sha256sum --strict -c debian13-arm64.tar.zst.sha256)
    python3 -IB build/tools/t733_sources.py report
    python3 -IB build/tools/t733.py check
else
    while read -r digest source; do
        case "$source" in
            artifacts/tmp/pi5.raw) continue ;;
            artifacts/output/checkpoints/62/kernel/*) target=$B/kernel/${source##*/} ;;
            artifacts/output/checkpoints/62/normal/*) target=artifacts/output/uefi/${source##*/} ;;
            *) target=$source ;;
        esac
        [[ ! -e $target && ! -L $target ]]
        mkdir -p "$(dirname "$target")"
        cp --reflink=auto "$inputs/$source" "$target"
    done <"$manifest"
fi
bash build/compile.sh BOARD=samsung-gts7fewifi TASK=validate
bash "$B/tools/build-vm.sh"
bash UEFI-ChromaOS/uefi/gts7fewifi/pack.sh
bash "$B/tests/test-normal-boot.sh"
sha256sum artifacts/output/{release/fydeos/fydeos.img.gz,uefi/boot.img} > artifacts/output/SM-T733-62.sha256
echo "PASS SM-T733 v62 normal image and boot payload"
