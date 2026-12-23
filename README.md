# alt-rom-thumbnailer

On-demand file previews for Wii and GameCube disc images. The helper reads the disc header, identifies the game and writes a PNG. It exits after each request. No ROM Properties installation, background service or administrator access is required.

**[v0.3.0](docs/releases/v0.3.0.md) adds file manager detection.** The installer detects Dolphin, Thunar, COSMIC Files, Nemo and Nautilus. **Stock sandboxed Nautilus and some Nemo builds cannot run this user-local helper.** The installer checks their native thumbnail factories before enabling them. Thunar and COSMIC Files displayed the offline test covers in Distrobox on Bazzite. Bubblewrap blocked both Nemo and Nautilus in the same environment.

- [File manager setup and competing thumbnailers](docs/file-managers.md)
- [Private Distrobox tests with synthetic discs](docs/desktop-testing.md)
- [Compatibility by desktop, console and format](docs/compatibility.md)
- [Manual thumbnail generation](#use-from-a-terminal)

| Disc image | How the helper finds the game |
|---|---|
| RVZ, WIA | Checks both uncompressed headers, normally 292 bytes total |
| ISO, GCM, RVM, NKit v1 ISO | Reads the raw disc prefix, marker and region when available |
| GCZ, NKit v1 GCZ | Verifies the first block and inflates it only when compressed, up to 2 MiB |
| WBFS | Follows the single occupied slot to the mapped disc header in the same file |
| Nintendo CISO, WBI | Checks the sparse block map and reads the mapped header |
| WDF v1 and v2 | Reconstructs the first 128 logical bytes from a bounded part of the chunk table |

Two copies of the same game can reuse the same downloaded image across formats. The helper only needs enough data to identify the disc. It never restores an NKit image, joins split files or converts a game.

**Privacy.** Online lookup is enabled by default. Without a matching local override, the helper may request a preferred image even when a fallback is cached. GameTDB can see your IP address and the requested game ID, artwork variant and language. The helper sends no ROM payloads, paths, filenames, titles, checksums or keys. Set `online = false` before enabling previews to use only local and cached art.

## Requirements

| What you want to do | What you need |
|---|---|
| Identify discs from the terminal | Linux, Python 3.11 or newer with SQLite and zlib, and a readable local disc image. |
| Install the helper or generate PNGs | [`Pillow>=11.1,<14`](requirements.txt) with PNG support in the same Python environment. The installer checks that Python can load Pillow in isolated mode (`-I`). |
| Automatic previews | A local file with a recognized MIME type, previews enabled, a sufficient size limit and one compatible desktop below. |
| [KDE Dolphin](docs/dolphin.md) | KIO 6.17 or newer. Prefer 6.32+ for filenames containing double quotes. |
| [Thunar](docs/file-managers.md#thunar) | Xfce Tumbler with DesktopThumbnailer and a working session bus. Prefer Tumbler 4.18+. |
| [COSMIC Files](docs/file-managers.md#cosmic-files) | A Linux build with desktop integration and external thumbnailer support. |
| [Nemo](docs/file-managers.md#nemo) | Cinnamon Desktop with `libcinnamon-desktop.so.4` and a passing offline factory test. Check the preview size limit. |
| [Nautilus](docs/file-managers.md#nautilus) | GNOME Desktop 4 with `libgnome-desktop-4.so.2` and a passing offline factory test. Standard Linux sandboxing normally prevents this. |
| Download artwork from GameTDB | Internet access over HTTPS. Local PNGs and previously cached artwork work offline. |

Bazzite with KDE Plasma 6 is the primary target. On SteamOS use Desktop Mode and check the installed KIO version. SteamOS has not been validated. The user-local installation requires no `sudo`, RPM layering or changes to the base system. Git is optional if you download the source archive. The `uv` setup below is optional too.

## Install for your account

**Testing inside Distrobox?** [Use the private test runner](docs/desktop-testing.md) to avoid replacing a host installation.

Extract the full source archive and open a terminal in its top-level directory, or clone the repository below. The installation uses `~/.local/bin` and the user XDG data directory.

```bash
git clone https://github.com/Rinku880/alt-rom-thumbnailer.git
cd alt-rom-thumbnailer
```

This clones the default branch. For pre-release testing, use `git switch develop` in the fresh checkout before running any commands below.

If your Python environment meets the requirements above, run `python3 install.py`. Alternatively, keep the interpreter and Pillow in a dedicated directory in your home folder so system image upgrades do not replace them. With [uv](https://docs.astral.sh/uv/getting-started/installation/) installed for your user, run the following once.

```bash
runtime="${XDG_DATA_HOME:-$HOME/.local/share}/alt-rom-thumbnailer/runtime"
uv venv --managed-python --python 3.13 "$runtime"
uv pip install --python "$runtime/bin/python" --only-binary=:all: -r requirements.txt
"$runtime/bin/python" install.py
```

The installer checks PNG support and the installed command. It records the absolute Python path, so keep that environment in place. The interpreter path must be short enough for a Linux shebang and contain no spaces. The checkout can move after installation. Keep your interpreter and Pillow patched, and rerun the installer with that same interpreter to update the program.

1. Read the installer summary. It checks executable names on your current `PATH`. It can enable multiple managers in one run. A failed factory test skips that target. If none qualify, installation stops and any existing installation stays in place.
2. Keep your existing converter MIME registrations. Run `python3 -m tools.check_mime --all` for Qt or add `--gio` to use GLib. See [optional registrations](docs/dolphin.md#optional-mime-registrations) when the desktop has no type for your files. The installer leaves the MIME database alone.
3. Restart the file manager and check the [preview settings](docs/file-managers.md). In Dolphin, go to **Configure Dolphin → Interface → Previews** and look for the tooltip ending in `alt-rom-thumbnailer.thumbnailer`. Enable previews in the folder and set a sufficient local size limit. Keep remote previews off to avoid copying large files.

**Upgrading from v0.1.0 or v0.2.0** requires running this installer with the same home, XDG data location and Python environment. Repeat your exclusions. It replaces the existing managed command and descriptor in place. Your config, artwork, cache, conversion menu and MIME definitions stay in place.

## Choose previews at install time

**ISO is enabled by default.** Run `python3 install.py` for all supported formats. Combine any exclusions you need in one command. For example, to skip ISO and WBFS and use only local or cached art, run the following.

```bash
python3 install.py --no-iso --no-wbfs --no-online
```

| Installer option | Effect on automatic previews |
|---|---|
| `--no-dolphin`, `--no-thunar`, `--no-cosmic` (or `--no-cosmic-files`) | Exclude individual desktop targets. |
| `--no-nemo`, `--no-nautilus` | Skip that factory test and target. Legacy Nemo and GNOME share a request format. |
| `--file-manager NAME` | Override detection. Repeat with `dolphin`, `thunar`, `cosmic`, `nemo` or `nautilus` to select several. Factory tests still apply. |
| `--no-iso` | Skip raw ISO, GCM, RVM and NKit ISO. Release the generic and compressed ISO registrations. |
| `--no-generic-iso` | Leave generic and compressed ISO types to other previewers. Keep raw images identified as Nintendo discs. |
| `--no-rvz`, `--no-wia`, `--no-wbfs`, `--no-wdf` | Skip the selected format. |
| `--no-gcz` | Skip GCZ, including NKit GCZ. |
| `--no-ciso` | Skip Nintendo CISO and WBI and release the generic compressed ISO type. |
| `--no-nkit` | Skip recognized NKit v1 ISO and GCZ while keeping ordinary ISO and GCZ. |
| `--no-wii`, `--no-gamecube` | Skip one console across all containers. |
| `--no-online` or `--offline` | Use local and cached images only. For a persistent offline preference covering manual CLI use too, set `online = false` in the config. |

**One registration serves all managers.** A manager flag removes that installation target. Other applications can still discover the same entry. See [the limits of individual exclusions](docs/file-managers.md#shared-registration) before changing providers.

Each install replaces the previous selection. Repeat exclusions on updates or run `python3 install.py` without flags to restore all formats. Restart affected managers after changes. Run `python3 install.py --help` for the complete list. Older scripts using `--iso` still work.

The installer puts exclusions in the shared preview command. Manual invocations such as `identify` remain available. Some formats share a MIME type, so the helper checks exclusions again after reading the header and before accessing artwork. KIO can give this helper unrelated ISOs and will not try another previewer if it declines a file. Choose `--no-generic-iso` if you want to keep those previews with another handler.

See [Dolphin setup and verification](docs/dolphin.md) for missing MIME definitions, plugin precedence, cache behavior and a desktop test.

## Use from a terminal

From the source directory, `python3 -m alt_rom_thumbnailer identify "/path/to/game.rvz"` prints JSON offline without installing Dolphin or Pillow.

After installation, choose an existing disc and a new output path. A successful `thumbnail` writes a PNG no larger than the requested edge. A missing preview returns a nonzero exit code.

```bash
app="$HOME/.local/bin/alt-rom-thumbnailer"
"$app" --version
disc="/path/to/game.rvz"
"$app" identify "$disc"
"$app" thumbnail "$disc" "$HOME/preview.png" 256
"$app" thumbnail "$disc" "$HOME/offline-preview.png" 128 --offline
```

The output must be new or an empty, singly linked, regular `.png` file owned by you, as created by KIO. Existing nonempty files are never overwritten. The helper opens disc inputs read-only. Header recognition cannot validate the rest of a disc.

## Choose artwork

Save a UTF-8 TOML file at `~/.config/alt-rom-thumbnailer/config.toml`, or under `$XDG_CONFIG_HOME` when set. All settings are optional. [config.example.toml](config.example.toml) lists the defaults. This example tries Italian PAL covers before English, then disc scans.

```toml
online = true
pal_language = "IT"
artwork = ["cover", "disc"]
cache_mib = 128
```

| Setting | Accepted values |
|---|---|
| `online` | `true` or `false`. The CLI flag `--offline` always wins. |
| `pal_language` | `EN`, `IT`, `FR`, `DE`, `ES`, `NL`, `PT`, `RU`. Other regions select their own language first. |
| `artwork` | Ordered, unique choices. `cover`, `cover3d` and `disc` can use GameTDB. `title` and `icon` currently select local images only. |
| `cache_mib` | 1–1024 MiB of image payloads. Changes apply on subsequent cache inserts. |

**Custom art wins.** Place static PNGs under `~/.local/share/alt-rom-thumbnailer/artwork/<platform>/` or the corresponding `$XDG_DATA_HOME` path. Use the platform and case-sensitive ID from `identify`.

- `wii/TSTP01.png` overrides every preference for that game.
- `gamecube/GCXJ02.disc.png` selects a local disc scan when `disc` is enabled.
- `wii/TSTP01.title.png` supplies a title screen when `title` is enabled.

The helper checks the general override first, then all enabled local kinds in order, then remote candidates in order. Each remote candidate checks the cache before a transfer. For example, a preferred cover may be requested before using a cached disc scan. Local art bypasses the download cache. PNGs must be at most 4 MiB, 4,096 pixels per side, and 4,000,000 pixels total. Animated images are rejected.

## Cache, failure behavior and removal

Artwork is stored under `$XDG_CACHE_HOME/alt-rom-thumbnailer`, normally `~/.cache/alt-rom-thumbnailer`. Up to 4,096 entries share a 128 MiB default payload budget plus SQLite overhead. The helper coordinates requests with file locks, allows two concurrent transfers and tries at most four candidate URLs within a four-second network budget. Socket timeout is at most two seconds.

Only HTTP 404 creates a six-hour missing-art entry. Connection errors and server failures pause requests briefly. For 429 or 503, numeric `Retry-After` values are bounded to 15–3,600 seconds, with a 60-second default. The helper can still return a cached alternative. Invalid downloads are discarded. Later invocations retry after any cooldown.

```bash
"$HOME/.local/bin/alt-rom-thumbnailer" clear-cache
python3 install.py --uninstall
```

The first command is optional. It clears the program's cached images, misses and cooldowns. Desktop preview caches are separate. The second removes only the managed executable and descriptor and refuses to overwrite locally edited files. It keeps preferences, personal artwork, the Python runtime and any existing MIME registration. Use the same home and XDG data paths for removal. Restart affected managers and re-enable a previous previewer if desired.

## Development

Run `python3 -W error -m unittest discover -v` in an environment with Pillow. The suite uses synthetic headers, temporary files, simulated responses and a loopback TLS server. No commercial games, keys or external network access are required. The TLS case needs the OpenSSL command. MIME tests use shared-mime-info and GIO. A session test uses `dbus-run-session` and a stand-in file manager. Missing optional tools cause explicit skips.

Read the [architecture and roadmap](docs/design.md), [platform inventory](docs/upstream-coverage.md) and [verification matrix](docs/compatibility.md). Each new format needs positive, conflicting and malformed fixtures. Keep game dumps, personal keys and downloaded artwork out of commits.

[MIT license](LICENSE) for the code. Artwork remains subject to its own rights.
