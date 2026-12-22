# Design and roadmap

Decision record, 22 December 2026. Target the host installation of KDE Dolphin on Bazzite. Generate one preview per invocation, then exit. The only required desktop contract is a local input path, an output PNG path and a pixel bound. No service, ROM Properties dependency, property sheets, achievements or general texture browser.

## First vertical slice

1. **Recognize the container** using a small read from a regular file. Reject bad RVZ metadata before considering a raw disc. Never walk a directory or expand a compressed disc.
2. **Parse the console header** using the Wii and GameCube signatures, regardless of MIME type or filename. Decode a six-character identifier, disc index and revision. Keep container and platform as separate fields.
3. **Resolve identity** with an evidence source for region. An ID is enough for GameTDB. Refuse ambiguous prototype lookups. Future databases should live behind this step, with expensive checksums reserved for an explicit import.
4. **Select candidates** from user preferences. Local per-game PNGs win. Online providers receive a validated identifier and artwork preferences. They do not receive a ROM path, file handle or arbitrary URL from a file.
5. **Resolve artwork** from a bounded cache before making network requests. Coordinate simultaneous helper processes, recheck after locking and limit total parallel transfers. Cache confirmed misses briefly and keep transport failures distinct. Offline mode must work without DNS.
6. **Render** a decoded, size-limited, metadata-free PNG. Reject unsafe outputs. The CLI and the KDE descriptor are adapters, so adding another file manager requires no parser changes.

Add a console by registering its probe or parser, supplying identity evidence and adding fixtures. Add a provider by mapping identity to ordered candidate URLs under its own cache namespace. Do not scatter per-console decisions through the cache, network client or installer.

## Why this stack

| Option | Assessment for the first release |
|---|---|
| Python 3.11+ with Pillow and SQLite | Selected. Standard library binary reads, TOML, TLS, process locking and transactions. One extra Python package for verified image decoding and resizing. Per-file interpreter startup is a cost to measure on cold folders. A stable user-managed interpreter avoids system Python ABI changes. |
| Rust with [nod](https://github.com/encounter/nod/blob/ebd80cac99b48a323200d84365e07a58cc27412d/Cargo.toml) | Strong candidate for future random access, filesystems and banners. MIT or Apache-2.0. Full disc access brings codecs and build complexity that header-only matching can avoid. |
| Go with [bodgit/rvz](https://github.com/bodgit/rvz/blob/bc439051cbedab7fe22a0c73bd2e7f19a310645e/reader.go) | Convenient single binary. The [BSD-3-Clause](https://github.com/bodgit/rvz/blob/bc439051cbedab7fe22a0c73bd2e7f19a310645e/LICENSE) reader also processes disc tables when opened. |
| Native C++ / Qt KF6 plugin | Native priority, high throughput potential. Requires compatible headers, ABI tracking and discoverable Qt plugin paths. A standard thumbnailer avoids changing Plasma's plugin search path. |

Our code uses [MIT](../LICENSE). Runtime dependencies are [CPython under the PSF license](https://docs.python.org/3/license.html), [Pillow under MIT-CMU](https://pillow.readthedocs.io/en/stable/about.html#license) and [public-domain SQLite](https://www.sqlite.org/copyright.html). Install dependencies separately. Retain their own notices and review bundled codecs if distributing a binary environment later. Dolphin Emulator, KIO and ROM Properties serve as behavioral references. No implementation code from them is vendored.

## Evidence and limits

- [Dolphin's format specification](https://github.com/dolphin-emu/dolphin/blob/413bd3dad0c594edfba8c06d38d3836d4536f0ff/docs/WiaAndRvz.md) and [reader](https://github.com/dolphin-emu/dolphin/blob/413bd3dad0c594edfba8c06d38d3836d4536f0ff/Source/Core/DiscIO/WIABlob.cpp#L92-L163) describe the two big-endian headers. The original 128-byte disc prefix starts at 0x58. Verify both small header digests for accidental corruption only. Passing these checks says nothing about the disc payload.
- [DiscIO](https://github.com/dolphin-emu/dolphin/tree/413bd3dad0c594edfba8c06d38d3836d4536f0ff/Source/Core/DiscIO) distinguishes disc magic from the physical region word at 0x458 for GameCube and 0x4e000 for Wii. RVZ's copied prefix omits those words. A market letter can be ambiguous, and PAL does not identify a preferred language.
- [GameTDB](https://www.gametdb.com/Wii/Downloads) groups Wii and GameCube. [Dolphin's cover client](https://github.com/dolphin-emu/dolphin/blob/413bd3dad0c594edfba8c06d38d3836d4536f0ff/Source/Core/UICommon/GameFile.cpp) and [region selection](https://github.com/dolphin-emu/dolphin/blob/413bd3dad0c594edfba8c06d38d3836d4536f0ff/Source/Core/Core/ConfigManager.cpp) establish the shared Wii artwork path and language conventions. The [ROM Properties implementation](https://github.com/GerbilSoft/rom-properties/blob/e01624b86b6a766012cd9342eade045936782b2e/src/libromdata/Console/GameCube.cpp#L2078-L2266) documents disc variants. Do not redistribute artwork with the project.
- [Libretro Thumbnails](https://docs.libretro.com/guides/roms-playlists-thumbnails/#thumbnails) uses system directories and playlist labels. A trusted local mapping from ID to canonical label is a prerequisite. Sending guesses based on private filenames risks incorrect previews and discloses paths.
- [KIO discovery](https://github.com/KDE/kio/blob/v6.33.0/src/gui/filepreviewjob.cpp#L749-L802) locates standard entries under XDG data directories and loads native plugins first. [Selection](https://github.com/KDE/kio/blob/v6.33.0/src/gui/previewjob.cpp#L227-L239) keeps the first enabled handler per MIME. [Execution](https://github.com/KDE/kio/blob/v6.33.0/src/gui/standardthumbnailjob.cpp) passes arguments to a process and consumes a temporary PNG. See the [upstream inventory](upstream-coverage.md) for the two RVZ MIME names and source versions.

## Roadmap and acceptance criteria

1. **Wii and GameCube RVZ.** Test integrity errors, short reads, ID inference, local artwork, GameTDB requests, missing covers, offline hits, corrupt images, duplicate requests and removal. Verify the descriptor with synthetic data. Require a real Bazzite Dolphin preview and live HTTPS check before advertising desktop support.
2. **Raw ISO/GCM.** Reuse the console parser. Test misleading extensions, a non-game ISO and sparse multi-gigabyte inputs. Opt in separately to generic ISO handling because a claimed MIME can displace an existing previewer.
3. **Disc variants and embedded assets.** Evaluate WIA, WBFS and GCZ one at a time. Compare bounded random access libraries for opening.bnr on GameCube. Keep Wii banner handling separate and do not bundle keys. Benchmark startup, I/O and memory before changing runtime or considering any service.
4. **Cartridges and handhelds.** Add DS/DSi header IDs and icons, then regional database mapping for older platforms and Libretro title screens. Test each byte order, container and artwork path independently.
5. **Broader coverage.** Work through the [upstream inventory](upstream-coverage.md), then other formats with reliable matches. Add desktop adapters only after testing their sandbox, network access, cache rules and removal on the target system.

Every milestone updates the [compatibility matrix](compatibility.md). Distinguish synthetic evidence, live services and desktop verification. A successful parser test alone never qualifies an entire console.
