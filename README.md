# Project ChromaOS Build Framework (`build`)

[![CI](https://github.com/Project-ChromaOS/build/actions/workflows/ci.yml/badge.svg)](https://github.com/Project-ChromaOS/build/actions/workflows/ci.yml)
[![License: GPL-3.0](https://img.shields.io/badge/License-GPL--3.0-blue.svg)](LICENSE)
![Docker: Ubuntu 24.04](https://img.shields.io/badge/Docker-Ubuntu%2024.04-blue)

Unified multi-device build workspace for **Project ChromaOS** — one command to sync source repositories, stage shared firmware sets, compile the Linux kernel & UEFI/Visor bootloader, build a bare-metal FydeOS/Linux image via [`ChromaOS`](https://github.com/Project-ChromaOS/ChromaOS), and run offline verification.

```text
compile.sh (BOARD=xiaomi-piano, TASK=all|sync|firmware|kernel|uefi|image|verify)
   ├── Project-ChromaOS/UEFI-ChromaOS   (Mu-Silicium + selector + Visor)
   ├── Project-ChromaOS/linux-chromaos  (ARM64 kernel Image + DTB + modules.tar.zst)
   ├── Project-ChromaOS/firmware        (shared SoC/WLAN/board firmware sets)
   ├── Project-ChromaOS/cros-container  (native pivot_root Linux container)
   ├── Project-ChromaOS/device_<vendor> (vendor repo: <codename>/device.yaml + overlays)
   └── Project-ChromaOS/ChromaOS        (initramfs + patchers + GPT/ESP builder)
```

## Samsung SM-T733 · 62

Use the [locked nine-repository checkout and normal image build](SM-T733-62.md) for this board. The recipe uses local firmware files, build tools and the original images. See the [SM-T733 contribution guide](CONTRIBUTING.md) for source ownership and verification.

## Quick Start

```bash
# List configured board recipes
./compile.sh --list-boards

# Sync all repositories into ../ (or a custom --workspace)
./compile.sh BOARD=xiaomi-piano TASK=sync

# Cross-validate board recipe, device.yaml (--strict-files), and firmware_sets
./compile.sh BOARD=xiaomi-piano TASK=validate

# Build flashable release from a FydeOS VMware image (or add --docker)
sudo ./compile.sh BOARD=xiaomi-piano TASK=image \
  VMWARE=/path/to/chromiumos.vmdk \
  MODE=loopback SIZE_GB=20

# Preview full pipeline without executing commands
./compile.sh BOARD=xiaomi-piano TASK=all VMWARE=/path/to/chromiumos.vmdk --dry-run
```

See [`boards/xiaomi-piano.yaml`](boards/xiaomi-piano.yaml), [`config/repos.yaml`](config/repos.yaml), and the [**Project ChromaOS Porting Handbook**](https://github.com/Project-ChromaOS/docs) for full documentation.

## Community

- **QQ Group (交流群)**: `1092274657`
