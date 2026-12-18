# Release procedure

Use the CMake project version as the single source for the CLI and MCP. Develop on `dev` and update the version there. Merge the tested changes
into `main` through a release pull request. When creating the pre-release,
explicitly select the verified `main` commit because GitHub defaults to `dev`.

1. Run Release manually on main with the candidate tag and publish disabled for a preview. Download the four artifacts from Actions. On Unix use unzip or restore execute permission with chmod +x voxelier.
2. Publish a GitHub **pre-release** for that commit using the same tag. This runs the EVEngine-style release sequence automatically. A draft alone does not trigger it.
3. The reusable CI builds and tests Windows, Linux and macOS core packages plus the Windows EVEngine package. Each ZIP is extracted and tested with the offline benchmark. The engine package also renders a CPU preview.
4. The final job uploads the four ZIPs and SHA256SUMS, downloads them again, verifies their hashes and promotes the pre-release. Optional demonstration assets have separate checksums.
5. Retry a transient failure by rerunning the failed jobs or dispatching Release on the existing tag with publish enabled. For a source fix use a new patch tag. Never move a published tag.

Local package test from the repository root after a Release build

```sh
python tools/package_release.py v0.1.1 core build/core
python tools/package_release.py v0.1.1 engine build
```
