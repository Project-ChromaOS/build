# Contributing an SM-T733 build change

Keep the normal SM-T733 build reproducible from the nine project repositories in [the release guide](SM-T733-62.md). External checkouts can be useful during development. Before submitting, bring required redistributable source files into the project that builds them. Avoid third-party checkout steps, submodule requirements, absolute workstation paths and network downloads during compilation.

## Source attribution

Keep copyright headers, licenses and notices with imported files. Record the original project, version or commit, local changes and paths in the owning repository. Review the import before updating the file checksum list.

| Component | Attribution within the project | File list |
| --- | --- | --- |
| Android interfaces, QRTR, rmtfs, tqftpserv, Hexagon RPC, camera and JPEG headers | device_samsung/gts7fewifi/third_party/README.md | device_samsung/gts7fewifi/tools/third-party.sha256 |
| SM7325 Mu platform, BootShim, BaseTools and support libraries | UEFI-ChromaOS/uefi/gts7fewifi/UPSTREAM.md | UEFI-ChromaOS/uefi/gts7fewifi/upstream.sha256 |
| Mesa 26.2.5 and libdrm 2.4.134 | Mesa-Chromaos/ports/arc32/README.md | Mesa-Chromaos/ports/arc32/sources.sha256 |

The project supplies the disabled KernelSU menu for this release. It contains no KernelSU implementation. Aloha and Samsung provide the vendor firmware and descriptors identified in the board source records. The build reads these inputs as ordinary files and checks the [vendor manifest](config/samsung-gts7fewifi-62.vendor.sha256). Keep proprietary inputs, private backups, generated images, signing material and personal logs out of commits.

## Verification and review

Run `python3 -B -m unittest discover -s tests` in the affected projects. Start with a clean locked workspace, run the source preflight, and test the changed steps offline. Verify the kernel configuration, firmware hashes and release images before updating a lock. Report hardware test coverage.

Publish tested changes to a development branch of your fork. An open pull request tracks its head branch immediately. Keep unfinished changes off that branch. When a feature or fix is ready, group related changes for review, update dependent pins and publish the build change last. Check the merged revisions before using the organization repositories for a new release.
