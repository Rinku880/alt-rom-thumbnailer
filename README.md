# alt-rom-thumbnailer

On-demand file previews for Wii and GameCube disc images. The helper reads the disc header, identifies the game and writes a PNG. It exits after each request. No ROM Properties installation, background service or administrator access is required.

**[v0.1.0](CHANGELOG.md)** enables RVZ previews by default. A Bazzite user reported that Dolphin displayed RVZ thumbnails automatically after installation. Raw ISO/GCM previews are experimental and require an explicit opt-in. See the [compatibility matrix](docs/compatibility.md) for console-specific tests and remaining checks.

| Input | Data read for identification | Region |
|---|---|---|
| RVZ | Normally 292 bytes, up to 4,168 | Inferred from the game ID and revision, sometimes unknown |
| Raw Wii ISO or GameCube ISO/GCM | 128-byte prefix and up to four bytes at a fixed offset | Disc field where available, otherwise inferred |

**Privacy.** Online lookup is enabled by default. When no suitable local or cached artwork exists, GameTDB can see your IP address and the requested game ID, artwork variant and language. The helper sends no ROM payloads, paths, filenames, titles, checksums or keys. Set `online = false` before enabling previews to use only local and cached art.

## Install on KDE Plasma 6

Target the host Dolphin file manager with KIO 6.17 or newer. Prefer KIO 6.32+ for filenames containing double quotes. Extract the full source archive and open a terminal in its top-level directory, or clone the repository below. The installation uses `~/.local/bin` and the user XDG data directory.

```bash
git clone https://github.com/Rinku880/alt-rom-thumbnailer.git
cd alt-rom-thumbnailer
```

If `python3 -I -c 'from PIL import Image'` works with a stable Python 3.11+ installation, run `python3 install.py`. Alternatively, keep the interpreter and Pillow in a dedicated directory in your home folder so system image upgrades do not replace them. With [uv](https://docs.astral.sh/uv/getting-started/installation/) installed for your user, run the following once.

```bash
runtime="$HOME/.local/share/alt-rom-thumbnailer/runtime"
uv venv --managed-python --python 3.13 "$runtime"
uv pip install --python "$runtime/bin/python" --only-binary=:all: -r requirements.txt
"$runtime/bin/python" install.py
```

The installer checks PNG support and the installed command. It records the absolute Python path, so keep that environment in place. The interpreter path must be short enough for a Linux shebang and contain no spaces. The checkout can move after installation. Keep your interpreter and Pillow patched, and rerun the installer with that same interpreter to update the program.

1. For a machine already using `application/x-rvz` or `application/x-rvz-image`, **keep the existing MIME definition**. Run `python3 -m tools.check_mime` from the checkout to check the match with synthetic data.
2. Fully quit and reopen Dolphin. In **Configure Dolphin → Interface → Previews**, enable the entry for the first RVZ MIME type. Its display name can be the MIME description. Hover over the row to check for `alt-rom-thumbnailer.thumbnailer`.
3. If an enabled ROM Properties previewer claims the same MIME type, disable its preview entry. This can affect its other formats. Leave its package installed. Enable previews in the folder and set the local size limit high enough for your largest disc. Keep remote previews off to avoid staging entire files.

Default installation covers RVZ. Run the same installer with `--iso` to opt into raw disc MIME types, including generic ISO images. This can take previews away from another ISO handler. KIO does not try the next plugin when a selected helper rejects a file. Run the installer again without `--iso` to revert.

See [Dolphin setup and verification](docs/dolphin.md) for missing MIME definitions, plugin precedence, cache behavior and a desktop test.

## Use from a terminal

Choose an existing disc and a new output path. `identify` works offline and prints JSON. A successful `thumbnail` writes a PNG no larger than the requested edge. A missing preview returns a nonzero exit code.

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

The first command is optional. It clears the program's cached images, misses and cooldowns. Dolphin keeps a separate preview cache. The second removes only the managed executable and descriptor and refuses to overwrite locally edited files. It keeps preferences, personal artwork, the Python runtime and any existing MIME registration. Fully quit and reopen Dolphin and re-enable a previous previewer if desired.

## Development

Run `python3 -W error -m unittest discover -v` in an environment with Pillow. The suite uses synthetic headers, temporary files, simulated responses and a loopback TLS server. No commercial games, keys or external network access are required. The TLS case needs the OpenSSL command, and the MIME test needs shared-mime-info and GIO. Missing optional tools cause explicit skips.

Read the [architecture and roadmap](docs/design.md), [platform inventory](docs/upstream-coverage.md) and [verification matrix](docs/compatibility.md). Each new format needs positive, conflicting and malformed fixtures. Keep game dumps, personal keys and downloaded artwork out of commits.

[MIT license](LICENSE) for the code. Artwork remains subject to its own rights.
