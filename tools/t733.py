#!/usr/bin/env python3
"""Synchronize the SM-T733 v62 source set without changing existing checkouts."""
import argparse
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

BUILD = Path(__file__).resolve().parents[1]
LOCK = BUILD / "config/samsung-gts7fewifi-62.json"
REPOS = ("ChromaOS", "UEFI-ChromaOS", "linux-chromaos", "cros-container",
         "device-samsung-gts7fewifi", "firmware", "docs", "Mesa-Chromaos")


def git(directory, *args):
    return subprocess.run(["git", "-C", str(directory), *args], check=True,
                          stdout=subprocess.PIPE, text=True).stdout.strip()


def validate(path, commit):
    if (path.is_symlink() or not (path / ".git").exists()
            or Path(git(path, "rev-parse", "--show-toplevel")).resolve() != path.resolve()
            or git(path, "rev-parse", "HEAD") != commit
            or git(path, "status", "--porcelain", "--untracked-files=normal")):
        raise ValueError(f"{path.name} is not a clean locked checkout. Use a new workspace.")


def sync(workspace, pins, source=None):
    if set(pins) != set(REPOS) or not all(isinstance(v, str) and re.fullmatch("[0-9a-f]{40}", v)
                                         for v in pins.values()):
        raise ValueError("Invalid SM-T733 source lock")
    missing = []
    for repo in REPOS:
        target = workspace / repo
        if target.exists() or target.is_symlink():
            validate(target, pins[repo])
        else:
            missing.append(repo)
    if missing and not source:
        raise ValueError("Missing locked checkouts: " + ", ".join(missing))
    if missing:
        workspace.mkdir(parents=True, exist_ok=True)
        local = Path(source).is_dir()
        if not local and not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?:/[a-zA-Z0-9_.-]+)+", source):
            raise ValueError("Provide an existing local mirror root or an HTTPS organization URL")
        with TemporaryDirectory(prefix=".sm-t733-", dir=workspace) as tmp:
            for repo in missing:
                dest = Path(tmp) / repo
                url = str(Path(source).resolve() / repo) if local else f"{source}/{repo}.git"
                print("Fetching", repo, pins[repo], flush=True)
                git(tmp, "init", "--quiet", str(dest))
                git(dest, "remote", "add", "origin", url)
                git(dest, "fetch", "--quiet", "--no-tags", "--depth=1", "origin", pins[repo])
                git(dest, "checkout", "--quiet", "--detach", pins[repo])
                validate(dest, pins[repo])
            for repo in missing:
                (Path(tmp) / repo).rename(workspace / repo)
    for repo in REPOS:
        print(repo, pins[repo])
    print("PASS SM-T733 v62 source lock")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("sync", "check"))
    parser.add_argument("--workspace", type=Path, default=BUILD.parent)
    parser.add_argument("--repo-root", help="HTTPS organization URL or local directory of mirrors")
    args = parser.parse_args()
    if args.task == "sync" and not args.repo_root:
        parser.error("sync requires --repo-root")
    try:
        sync(args.workspace.resolve(), json.loads(LOCK.read_text(encoding="ascii")),
             args.repo_root if args.task == "sync" else None)
    except (ValueError, subprocess.CalledProcessError, OSError) as exc:
        parser.exit(1, f"Source check failed: {exc}\n")


if __name__ == "__main__":
    main()
