# Changelog

## v0.3.0 — Unreleased

- Select detected Linux file managers together using one XDG entry. Preserve Dolphin's plugin ID, existing Wii and GameCube readers, ISO defaults and all [exclusions](README.md#choose-previews-at-install-time).
- Add Thunar through Tumbler and COSMIC Files through its native desktop loader. Validate pre-created temporary files, including extensionless outputs. Preserve the manual CLI's PNG rule.
- Enable Nemo and Nautilus only after an offline test through the installed thumbnail factory. Normal GNOME sandboxing and some Cinnamon builds prevent user-local generation. Leave those security policies intact.
- Protect an existing launcher against mismatched XDG homes. Add a [private Distrobox test runner](docs/desktop-testing.md), GIO diagnostics and a [guide to competing providers](docs/file-managers.md).
- Report Bubblewrap failures that prevent the desktop from launching the user-local helper. Preserve sandbox settings and keep raw debug output private.
- Record automated evidence and the Bazzite Distrobox results in the [compatibility matrix](docs/compatibility.md). [Release notes](docs/releases/v0.3.0.md) are ready for review.

## v0.2.0 — 2026-12-22

Wii and GameCube previews now include ISO by default. Existing installations can reuse artwork downloaded for RVZ copies of the same games.

- Add WIA, GCZ, single-disc WBFS, Nintendo CISO/WBI and WDF v1/v2 readers for Wii and GameCube. Recognize NKit v1 markers in raw images and the first GCZ block.
- Reuse the same artwork preferences, overrides and cache across containers. The helper reads only the fields needed for identification and inflates at most one bounded GCZ block.
- Enable generic and compressed ISO previews by default alongside console-specific and shared converter MIME types. Existing `--iso` commands still work.
- Add [installer options](README.md#choose-previews-at-install-time) to skip formats, consoles, generic ISO registration or online artwork. Repeat exclusions on updates.
- List overlapping standard thumbnailers with `python3 -m tools.check_mime --conflicts`. See the [Dolphin guide](docs/dolphin.md#disable-competing-thumbnailers) for native plugins and how to switch back.
- Check all filename variants using `python3 -m tools.check_mime --all`. A separate optional XML file supplies missing extension rules without changing existing ones.

Run `python3 install.py` with the same Python environment as before and fully restart Dolphin. Use `--no-generic-iso` to leave generic ISO images to another previewer, or `--no-iso` to skip raw ISO, GCM and RVM as well. [Test coverage](docs/compatibility.md) distinguishes synthetic checks from desktop reports.

## v0.1.0 — 2026-12-22

First release for Wii and GameCube RVZ previews in KDE Dolphin.

- Identify discs from their headers without decompressing the image. Report the game ID, console, disc number, revision and region estimate.
- Choose local PNGs or request covers, 3D covers and disc scans from GameTDB. Reuse cached artwork offline.
- Install and remove the helper under your own account. The default installation handles both RVZ MIME names and leaves existing conversion tools and MIME definitions in place.
- Check the installed version with `~/.local/bin/alt-rom-thumbnailer --version`.

Online lookups are enabled by default and send the game ID, artwork variant and language to GameTDB. Set `online = false` for local and cached art only.

Automatic RVZ previews were reported on Bazzite. The report did not identify the artwork source or distinguish the two consoles. Raw ISO/GCM previews remain experimental and require `install.py --iso`. See the [compatibility matrix](docs/compatibility.md) for test coverage.
