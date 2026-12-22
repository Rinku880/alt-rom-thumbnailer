# Compatibility matrix

Development snapshot, 22 December 2026. **Tested** means an automated test passed for that layer using generated data. Desktop reports are recorded separately.

## Console capabilities

| Console | Header identity | Region evidence | Artwork selection tested | Still missing |
|---|---|---|---|---|
| Nintendo Wii | ID6, disc index, revision | Physical word when readable, otherwise inferred market | Custom PNGs, GameTDB URL selection, simulated download and offline cache | Embedded banners, database title resolution |
| Nintendo GameCube | ID6, disc index, revision | Physical word when readable, otherwise inferred market | Custom PNGs, GameTDB URL selection including multi-disc variants, simulated download and offline cache | Embedded banners, database title resolution |
| All other platforms | Unimplemented | Unimplemented | Unimplemented | See [upstream targets](upstream-coverage.md) |

A six-character game ID is the current identity. The CLI does not claim a commercial title, verify a dump or uniquely identify every prototype, modification or multi-game disc. Known ambiguous prototype and Datel identifiers bypass online matching. The physical region field can group several markets.

## File formats

**RVZ on Bazzite.** On 22 December 2026, a user reported that Dolphin displayed RVZ previews automatically after installation, without manual setup. The report did not distinguish Wii from GameCube or identify which previewer and artwork source supplied the images.

| Console | Container | Header parser | CLI PNG | KIO registration | Bazzite preview |
|---|---|---|---|---|---|
| Wii | RVZ | Tested | Tested | Both names, default | RVZ reported working, console unspecified |
| GameCube | RVZ | Tested | Tested | Both names, default | RVZ reported working, console unspecified |
| Wii | Raw ISO | Tested | Tested | Opt-in | Pending |
| GameCube | Raw ISO / GCM layout | Tested | Tested | Opt-in | Pending |
| Wii / GameCube | WIA, GCZ, CISO, NKit-specific variants | Unimplemented | Unverified | None dedicated | Unverified |
| Wii | WBFS, split WBFS, WAD | Unimplemented | Unverified | None dedicated | Unverified |
| GameCube | TGC | Unimplemented | Unverified | None dedicated | Unverified |

Container detection uses bytes. A file preserving the first 128 raw bytes can resemble an ISO even when the remaining payload is different. A matching prefix does not establish support for another format. No disc payload is decompressed. Header-only checks cannot detect corruption elsewhere.

## Evidence

- [Header fixtures](../tests/fixtures.py) and [format tests](../tests/test_formats.py) cover both platforms, contradictory signatures, both RVZ header checksums, version and length bounds, and sparse 5 GiB files. Typical RVZ reads total 292 bytes. Raw disc probes request at most 132.
- [CLI tests](../tests/test_cli.py) exercise both formats on both consoles, including offline reuse in a fresh process. [Artwork tests](../tests/test_artwork.py) cover per-ID overrides, locale fallback, limits, eviction, cooldowns and multiple simultaneous callers.
- [Network tests](../tests/test_network.py) use simulated HTTP responses and an actual TLS handshake against a loopback server with a temporary certificate. The live GameTDB endpoint remains unverified. [PNG tests](../tests/test_images.py) exercise malformed chunks, transparency, size limits and unsafe output paths.
- [Installer tests](../tests/test_install.py) execute the installed zipapp from outside the checkout with modeled KIO arguments and an empty temporary PNG. They check rollback, updates and removal. [MIME tests](../tests/test_mime.py) exercise generated XDG databases with each name and both together. GIO was used on this runner. The [desktop acceptance test](dolphin.md) covers provider selection and fresh downloads.
- The complete suite ran on Debian 13 with Python 3.12.16 / Pillow 13.0.0 and Python 3.13.5 / Pillow 11.1.0. The Python 3.11 minimum, Bazzite update persistence and other desktops remain unverified.

New results should identify the environment, input type, matching evidence, image source and desktop behavior. Keep the upstream platform inventory separate from these results.

## Initial performance check

On the Debian test runner with Python 3.13, the installed command took a median of about 196 ms to identify a synthetic RVZ and 313 ms to render a 128-pixel preview from a 160 × 224 local PNG. Each measurement used 12 fresh processes and included scheduling and interpreter startup. This is a preliminary result on a shared runner. Measure first-folder latency on Bazzite before calling the design fast enough for a large library. KIO can reuse completed previews without starting another process.
