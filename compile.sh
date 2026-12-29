#!/usr/bin/env bash
set -euo pipefail

# Unified multi-device build entrypoint for Project ChromaOS.
# Supports both KEY=VALUE syntax (BOARD=xiaomi-piano TASK=image) and --flags.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

BOARD=""
TASK="image"
WORKSPACE="$(dirname "$SCRIPT_DIR")"
VMWARE="${FYDEOS:-${VMWARE:-}}"
RECOVERY=""
LINUX_ROOTFS=""
MODE=""
SIZE_GB=""
OUT=""
VENDOR=""
CODENAME=""
SOC=""
GPU_PROFILE="generic-drm"
NO_GZIP=0
DRY_RUN=0
USE_DOCKER=0
LIST_BOARDS=0

usage() {
  cat <<'EOF'
Usage: ./compile.sh [BOARD=xiaomi-piano] [TASK=...] [options]

Tasks:
  sync       Clone/update all required Project-ChromaOS repositories in WORKSPACE
  validate   Validate board recipe, device.yaml (--strict-files), and firmware_sets
  new-board  Scaffold device_<vendor>/<codename> and boards/<vendor>-<codename>.yaml
  firmware   Stage shared firmware_sets from Project-ChromaOS/firmware
  kernel     Build kernel Image, DTB, and modules.tar.zst via linux-chromaos
  uefi       Print or run UEFI-ChromaOS Mu-Silicium + Visor build instructions
  image      Run ChromaOS/tools/chroma-build.py
  chromebookos  Prepare ChromebookOS (Android 17 Desktop) images, overlays & initramfs
  verify     Run ChromaOS/tools/verify-image.py
  all        Run firmware -> kernel -> validate -> UEFI -> image -> verify

Options / Env Vars:
  --board, BOARD=...          Board config under boards/<board>.yaml
  --task, TASK=...            Pipeline task (default: image)
  --workspace, WORKSPACE=...  Parent directory containing ChromaOS repos (default: ../)
  --fydeos, FYDEOS=...        Path to an official ARM64 .raw / .img / .vmdk / .ova
  --vmware, VMWARE=...        Alias for --fydeos
  --recovery, RECOVERY=...    Path to ChromebookOS recovery .bin (for TASK=chromebookos)
  --linux-rootfs PATH         Optional pre-built Linux container tarball/dir
  --mode, MODE=...            loopback | raw | both (default from board yaml)
  --size-gb, SIZE_GB=...      Target disk size in GiB (default from board yaml)
  --out, OUT=...              Output directory (default: output/<board>)
  --vendor / --codename / --soc / --gpu-profile   Metadata for TASK=new-board
  --docker                    Run inside build/docker/Dockerfile container
  --no-gzip                   Skip gzip compression on output image
  --list-boards               List available boards and exit
  --dry-run                   Print resolved commands without executing
EOF
}

ORIG_ARGS=("$@")
while [[ $# -gt 0 ]]; do
  case "$1" in
    BOARD=*) BOARD="${1#BOARD=}"; shift ;;
    TASK=*) TASK="${1#TASK=}"; shift ;;
    WORKSPACE=*) WORKSPACE="${1#WORKSPACE=}"; shift ;;
    VMWARE=*|FYDEOS=*) VMWARE="${1#*=}"; shift ;;
    RECOVERY=*) RECOVERY="${1#RECOVERY=}"; shift ;;
    MODE=*) MODE="${1#MODE=}"; shift ;;
    SIZE_GB=*) SIZE_GB="${1#SIZE_GB=}"; shift ;;
    OUT=*) OUT="${1#OUT=}"; shift ;;
    VENDOR=*) VENDOR="${1#VENDOR=}"; shift ;;
    CODENAME=*) CODENAME="${1#CODENAME=}"; shift ;;
    SOC=*) SOC="${1#SOC=}"; shift ;;
    GPU_PROFILE=*) GPU_PROFILE="${1#GPU_PROFILE=}"; shift ;;
    --board) BOARD="${2:?missing board}"; shift 2 ;;
    --task) TASK="${2:?missing task}"; shift 2 ;;
    --workspace) WORKSPACE="${2:?missing workspace}"; shift 2 ;;
    --vmware|--fydeos) VMWARE="${2:?missing FydeOS image path}"; shift 2 ;;
    --recovery) RECOVERY="${2:?missing recovery path}"; shift 2 ;;
    --linux-rootfs) LINUX_ROOTFS="${2:?missing rootfs path}"; shift 2 ;;
    --mode) MODE="${2:?missing mode}"; shift 2 ;;
    --size-gb) SIZE_GB="${2:?missing size-gb}"; shift 2 ;;
    --out) OUT="${2:?missing out}"; shift 2 ;;
    --vendor) VENDOR="${2:?missing vendor}"; shift 2 ;;
    --codename) CODENAME="${2:?missing codename}"; shift 2 ;;
    --soc) SOC="${2:?missing soc}"; shift 2 ;;
    --gpu-profile) GPU_PROFILE="${2:?missing gpu-profile}"; shift 2 ;;
    --docker) USE_DOCKER=1; shift ;;
    --no-gzip) NO_GZIP=1; shift ;;
    --list-boards) LIST_BOARDS=1; shift ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
  esac
done

if [[ "$USE_DOCKER" -eq 1 ]]; then
  IMAGE_TAG="${CHROMA_DOCKER_IMAGE:-chroma-build:ubuntu24.04}"
  WS_ABS="$(cd "$WORKSPACE" && pwd)"
  INNER_ARGS=()
  for a in "${ORIG_ARGS[@]}"; do
    [[ "$a" == "--docker" ]] && continue
    INNER_ARGS+=("$a")
  done
  if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "+ docker build -t $IMAGE_TAG -f $SCRIPT_DIR/docker/Dockerfile $SCRIPT_DIR"
    echo "+ docker run --rm --privileged -v $WS_ABS:/workspace -w /workspace/$(basename "$SCRIPT_DIR") $IMAGE_TAG ./compile.sh ${INNER_ARGS[*]} --workspace /workspace"
    exit 0
  fi
  docker build -t "$IMAGE_TAG" -f "$SCRIPT_DIR/docker/Dockerfile" "$SCRIPT_DIR"
  exec docker run --rm --privileged -v "$WS_ABS:/workspace" -w "/workspace/$(basename "$SCRIPT_DIR")" \
    "$IMAGE_TAG" ./compile.sh "${INNER_ARGS[@]}" --workspace /workspace
fi

PY_ARGS=()
[[ "$LIST_BOARDS" -eq 1 ]] && PY_ARGS+=(--list-boards)
[[ -n "$BOARD" ]] && PY_ARGS+=(--board "$BOARD")
[[ -n "$TASK" ]] && PY_ARGS+=(--task "$TASK")
[[ -n "$WORKSPACE" ]] && PY_ARGS+=(--workspace "$WORKSPACE")
[[ -n "$VMWARE" ]] && PY_ARGS+=(--vmware "$VMWARE")
[[ -n "$RECOVERY" ]] && PY_ARGS+=(--recovery "$RECOVERY")
[[ -n "$LINUX_ROOTFS" ]] && PY_ARGS+=(--linux-rootfs "$LINUX_ROOTFS")
[[ -n "$MODE" ]] && PY_ARGS+=(--mode "$MODE")
[[ -n "$SIZE_GB" ]] && PY_ARGS+=(--size-gb "$SIZE_GB")
[[ -n "$OUT" ]] && PY_ARGS+=(--out "$OUT")
[[ "$NO_GZIP" -eq 1 ]] && PY_ARGS+=(--no-gzip)
[[ "$DRY_RUN" -eq 1 ]] && PY_ARGS+=(--dry-run)
[[ -n "$VENDOR" ]] && PY_ARGS+=(--vendor "$VENDOR")
[[ -n "$CODENAME" ]] && PY_ARGS+=(--codename "$CODENAME")
[[ -n "$SOC" ]] && PY_ARGS+=(--soc "$SOC")
[[ -n "$GPU_PROFILE" ]] && PY_ARGS+=(--gpu-profile "$GPU_PROFILE")

exec python3 "$SCRIPT_DIR/lib/chroma_meta.py" "${PY_ARGS[@]}"
