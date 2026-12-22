# Design and roadmap

Decision record, 22 December 2026. Target the host installation of KDE Dolphin on Bazzite. Generate one preview per invocation, then exit. The only required desktop contract is a local input path, an output PNG path and a pixel bound. No service, ROM Properties dependency, property sheets, achievements or general texture browser.

## Preview pipeline

1. **Recognize the container** using a small read from a regular file. Dispatch the first four bytes through the registry in `formats.py`. Each reader checks its full signature and bounds. A rejected known container never falls through to the raw parser. Work on one read-only descriptor and never open sibling parts. Only GCZ may need to inflate a single bounded block.
2. **Parse the console header** using the Wii and GameCube signatures, regardless of MIME type or filename. Decode a six-character identifier, disc index and revision. Keep container and platform as separate fields.
3. **Resolve identity** with an evidence source for region. An ID is enough for GameTDB. Refuse ambiguous prototype lookups. Future databases should live behind this step, with expensive checksums reserved for an explicit import.
4. **Select candidates** from user preferences. Local per-game PNGs win. Online providers receive a validated identifier and artwork preferences. They do not receive a ROM path, file handle or arbitrary URL from a file.
5. **Resolve artwork** from a bounded cache before making network requests. Coordinate simultaneous helper processes, recheck after locking and limit total parallel transfers. Cache confirmed misses briefly and keep transport failures distinct. Offline mode must work without DNS.
6. **Render** a decoded, size-limited, metadata-free PNG. Reject unsafe outputs. The CLI and the KDE descriptor are adapters, so adding another file manager requires no parser changes.

Add a console by registering its probe or parser, supplying identity evidence and adding fixtures. Add a provider by mapping identity to ordered candidate URLs under its own cache namespace. Do not scatter per-console decisions through the cache, network client or installer.

### Installer selection

The installer writes one descriptor with a stable plugin ID. It omits excluded dedicated MIME types, keeps shared routes needed by other formats and passes the selected preview exclusions as fixed arguments. `previews.py` defines the exclusions used by both command parsers and the MIME diagnostic. The thumbnail command checks the parsed platform and container before loading settings or resolving artwork. This catches shared MIME types and misleading extensions. A CLI identification request is independent of the installed selection.

## Why this stack

| Option | Assessment for the first release |
|---|---|
| Python 3.11+ with Pillow and SQLite | Selected. Standard library binary reads, TOML, TLS, process locking and transactions. One extra Python package for verified image decoding and resizing. Per-file interpreter startup is a cost to measure on cold folders. A stable user-managed interpreter avoids system Python ABI changes. |
| Rust with [nod](https://github.com/encounter/nod/blob/ebd80cac99b48a323200d84365e07a58cc27412d/Cargo.toml) | Strong candidate for future random access, filesystems and banners. MIT or Apache-2.0. Full disc access brings codecs and build complexity that header-only matching can avoid. |
| Go with [bodgit/rvz](https://github.com/bodgit/rvz/blob/bc439051cbedab7fe22a0c73bd2e7f19a310645e/reader.go) | Convenient single binary. The [BSD-3-Clause](https://github.com/bodgit/rvz/blob/bc439051cbedab7fe22a0c73bd2e7f19a310645e/LICENSE) reader also processes disc tables when opened. |
| Native C++ / Qt KF6 plugin | Native priority, high throughput potential. Requires compatible headers, ABI tracking and discoverable Qt plugin paths. A standard thumbnailer avoids changing Plasma's plugin search path. |

Our code uses [MIT](../LICENSE). Runtime dependencies are [CPython under the PSF license](https://docs.python.org/3/license.html), [Pillow under MIT-CMU](https://pillow.readthedocs.io/en/stable/about.html#license) and [public-domain SQLite](https://www.sqlite.org/copyright.html). Install dependencies separately. Retain their own notices and review bundled codecs if distributing a binary environment later. The GCZ reader uses Python’s built-in interface to [zlib](https://zlib.net/zlib_license.html). Dolphin Emulator, Wiimm’s ISO Tools, NKit, nod, KIO and ROM Properties serve as behavioral references. No implementation code from them is vendored.

## Evidence and limits

- [Dolphin's format specification](https://github.com/dolphin-emu/dolphin/blob/413bd3dad0c594edfba8c06d38d3836d4536f0ff/docs/WiaAndRvz.md) and [reader](https://github.com/dolphin-emu/dolphin/blob/413bd3dad0c594edfba8c06d38d3836d4536f0ff/Source/Core/DiscIO/WIABlob.cpp#L92-L163) describe the two big-endian headers. The original 128-byte disc prefix starts at 0x58. Verify both small header digests for accidental corruption only. Passing these checks says nothing about the disc payload.
- [DiscIO](https://github.com/dolphin-emu/dolphin/tree/413bd3dad0c594edfba8c06d38d3836d4536f0ff/Source/Core/DiscIO) distinguishes disc magic from the physical region word at 0x458 for GameCube and 0x4e000 for Wii. The RVZ and WIA copied prefixes omit those words. A market letter can be ambiguous, and PAL does not identify a preferred language.
- [Dolphin GCZ reader](https://github.com/dolphin-emu/dolphin/blob/413bd3dad0c594edfba8c06d38d3836d4536f0ff/Source/Core/DiscIO/CompressedBlob.cpp#L123-L212) and [nod writer](https://github.com/encounter/nod/blob/ebd80cac99b48a323200d84365e07a58cc27412d/nod/src/io/gcz.rs#L261-L280) describe the block pointers, checksums and sector-sized variants. [NKit v1 Wii](https://github.com/Nanook/NKitv1/blob/31ac76828e6533ba3981eeda79ebfba2f16102af/NKit/Conversion/Writers/NkitWriterWii.cs#L214) and [GameCube](https://github.com/Nanook/NKitv1/blob/31ac76828e6533ba3981eeda79ebfba2f16102af/NKit/Conversion/Writers/NkitWriterGc.cs#L134) preserve the identifying prefix. The marker is only a format hint.
- [Wiimm’s WBFS directory](https://github.com/Wiimm/wiimms-iso-tools/blob/fc1c0b840cb3ac41ca6e4f1d5e16da12b47eab58/project/src/libwbfs/libwbfs.c#L449-L513) can hold multiple titles and a [separate metadata ID](https://github.com/Wiimm/wiimms-iso-tools/blob/fc1c0b840cb3ac41ca6e4f1d5e16da12b47eab58/project/src/libwbfs/libwbfs.c#L1773-L1783). Reject ambiguous volumes. Use the actual first mapped block even if the directory copy has a different ID.
- [Dolphin CISO](https://github.com/dolphin-emu/dolphin/blob/413bd3dad0c594edfba8c06d38d3836d4536f0ff/Source/Core/DiscIO/CISOBlob.h#L14-L31) and [Wiimm’s implementation](https://github.com/Wiimm/wiimms-iso-tools/blob/fc1c0b840cb3ac41ca6e4f1d5e16da12b47eab58/project/src/lib-ciso.c#L237-L284) describe a fixed presence map. [WBI](https://wit.wiimm.de/wit/cmd-convert.html) uses this same layout. A sparse hole supplies no region evidence.
- [WDF v1 and v2](https://wit.wiimm.de/info/wdf.html) map virtual byte ranges to stored chunks. Follow the [table placement rules](https://github.com/Wiimm/wiimms-iso-tools/blob/fc1c0b840cb3ac41ca6e4f1d5e16da12b47eab58/project/src/lib-wdf.c#L598-L711) and bound all reads regardless of the advertised chunk count.
- [GameTDB](https://www.gametdb.com/Wii/Downloads) groups Wii and GameCube. [Dolphin's cover client](https://github.com/dolphin-emu/dolphin/blob/413bd3dad0c594edfba8c06d38d3836d4536f0ff/Source/Core/UICommon/GameFile.cpp) and [region selection](https://github.com/dolphin-emu/dolphin/blob/413bd3dad0c594edfba8c06d38d3836d4536f0ff/Source/Core/Core/ConfigManager.cpp) establish the shared Wii artwork path and language conventions. The [ROM Properties implementation](https://github.com/GerbilSoft/rom-properties/blob/e01624b86b6a766012cd9342eade045936782b2e/src/libromdata/Console/GameCube.cpp#L2078-L2266) documents disc variants. Do not redistribute artwork with the project.
- [Libretro Thumbnails](https://docs.libretro.com/guides/roms-playlists-thumbnails/#thumbnails) uses system directories and playlist labels. A trusted local mapping from ID to canonical label is a prerequisite. Sending guesses based on private filenames risks incorrect previews and discloses paths.
- [KIO discovery](https://github.com/KDE/kio/blob/v6.33.0/src/gui/filepreviewjob.cpp#L749-L802) locates standard entries under XDG data directories and loads native plugins first. [Selection](https://github.com/KDE/kio/blob/v6.33.0/src/gui/previewjob.cpp#L227-L239) keeps the first enabled handler per MIME. [Execution](https://github.com/KDE/kio/blob/v6.33.0/src/gui/standardthumbnailjob.cpp) passes arguments to a process and consumes a temporary PNG. See the [upstream inventory](upstream-coverage.md) for the two RVZ MIME names and source versions.

## Roadmap and acceptance criteria

1. **Wii and GameCube RVZ.** Test integrity errors, short reads, ID inference, local artwork, GameTDB requests, missing covers, offline hits, corrupt images, duplicate requests and removal. Verify the descriptor with synthetic data. Require a real Bazzite Dolphin preview and live HTTPS check before advertising desktop support.
2. **Raw ISO/GCM.** Reuse the console parser. Test misleading extensions, a non-game ISO and sparse multi-gigabyte inputs. Include generic ISO registration by default. Offer a separate opt-out for users who rely on another ISO previewer.
3. **Disc variants and embedded assets.** Verify WIA, WBFS, GCZ, NKit, CISO and WDF against real converter output on Bazzite. Resolve TGC ID collisions and obtain independent fixtures for NASOS, DPF and RPF before adding them. Compare bounded random access libraries for opening.bnr on GameCube. Keep Wii banner handling separate and do not bundle keys. Benchmark startup, I/O and memory before changing runtime or considering any service.
4. **Cartridges and handhelds.** Add DS/DSi header IDs and icons, then regional database mapping for older platforms and Libretro title screens. Test each byte order, container and artwork path independently.
5. **Broader coverage.** Work through the [upstream inventory](upstream-coverage.md), then other formats with reliable matches.

Every milestone updates the [compatibility matrix](compatibility.md). Distinguish synthetic evidence, live services and desktop verification. A successful parser test alone never qualifies an entire console.

### File manager roadmap

Future releases will extend automatic thumbnail previews beyond KDE Dolphin. Each new integration will reuse the existing disc readers, artwork providers and cache. Before listing a file manager as supported, verify user-local installation and removal, thumbnailer discovery, sandbox restrictions, network access and cached previews while offline.
