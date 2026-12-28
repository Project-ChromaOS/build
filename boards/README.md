# Board Recipes (`boards/`)

Each `.yaml` file under `boards/` registers a target device for `./compile.sh BOARD=<name>`.

Copy `_template.yaml` to `<vendor>-<codename>.yaml` (for example `oneplus-dodge.yaml`) and run:

```bash
./compile.sh BOARD=<vendor>-<codename> TASK=validate
```

## Schema

- `board`: Board recipe slug matching the filename.
- `device_repo`: Git URL, branch, workspace vendor repo directory (`device_<vendor>`), and optional `subdir` (`<codename>`). Omit `subdir` only for legacy single-device repos.
- `kernel`: Source repo (`linux-chromaos`), DTB path under `arch/arm64/boot/dts/`, expected `version`, and ordered Kconfig `fragments`.
- `uefi`: Bootloader repo (`UEFI-ChromaOS` or external) and type (`mu-visor` or `systemd-boot`).
- `firmware_sets`: List of shared firmware paths inside [`Project-ChromaOS/firmware`](https://github.com/Project-ChromaOS/firmware).
- `image`: Default `ChromaOS` build mode (`loopback` / `raw`) and disk size (`default_size_gb`).
