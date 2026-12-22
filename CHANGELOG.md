# Changelog

## v0.1.0 — 2026-12-22

First release for Wii and GameCube RVZ previews in KDE Dolphin.

- Identify discs from their headers without decompressing the image. Report the game ID, console, disc number, revision and region estimate.
- Choose local PNGs or request covers, 3D covers and disc scans from GameTDB. Reuse cached artwork offline.
- Install and remove the helper under your own account. The default installation handles both RVZ MIME names and leaves existing conversion tools and MIME definitions in place.
- Check the installed version with `~/.local/bin/alt-rom-thumbnailer --version`.

Online lookups are enabled by default and send the game ID, artwork variant and language to GameTDB. Set `online = false` for local and cached art only.

Automatic RVZ previews were reported on Bazzite. The report did not identify the artwork source or distinguish the two consoles. Raw ISO/GCM previews remain experimental and require `install.py --iso`. See the [compatibility matrix](docs/compatibility.md) for test coverage.
