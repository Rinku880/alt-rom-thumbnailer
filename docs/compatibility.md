# Compatibility matrix

Version 0.3.0 candidate, 23 December 2026. **Tested** means an automated test passed for that layer using generated data. Desktop reports are recorded separately.

## File manager support

| File manager | Integration and automated evidence | Real desktop evidence |
|---|---|---|
| [KDE Dolphin](dolphin.md) | KIO 6.17+ entry and simulated arguments. All 22 console and filename combinations rendered. | Bazzite RVZ and ISO reports for earlier versions. Candidate regression check pending. |
| [Thunar](file-managers.md#thunar) | Tumbler DesktopThumbnailer command, quoted paths, temporary PNG and opt-out tested. | Reported working with synthetic samples in Distrobox on Bazzite. |
| [COSMIC Files](file-managers.md#cosmic-files) | Desktop loader arguments and pre-created extensionless output tested. | Reported working with synthetic samples in Distrobox on Bazzite. |
| [Nemo](file-managers.md#nemo) | Both temporary filenames tested. Simulated native factory calls with actual staged helper. | **Blocked on the tested build.** Cinnamon Desktop started Bubblewrap, which could not run the user-local helper. |
| [Nautilus](file-managers.md#nautilus) | GNOME temporary output and simulated factory success and failure tested. | **Blocked on the tested build.** GNOME Desktop started Bubblewrap, which could not run the user-local helper. |

On 23 December 2026 a tester ran the [private desktop tests](desktop-testing.md) in Distrobox on Bazzite. Thunar and COSMIC Files displayed the synthetic covers. This report does not verify each format individually, full-size images, downloads or native host installations.

For Nemo and Nautilus, both desktop libraries discovered the temporary entry and requested the right command. [Bubblewrap could not start it](file-managers.md#bubblewrap-launch-failures) before either GUI opened. These builds cannot generate previews with this user-local installation. Other builds must pass the offline check before the installer enables them.

[The command line](../README.md#use-from-a-terminal) works independently. No console or disc reader changed in this phase.

## Console capabilities

| Console | Header identity | Region evidence | Artwork selection tested | Still missing |
|---|---|---|---|---|
| Nintendo Wii | ID6, disc index, revision | Physical word when readable, otherwise inferred market | Custom PNGs, GameTDB URL selection, simulated download and offline cache | Embedded banners, database title resolution |
| Nintendo GameCube | ID6, disc index, revision | Physical word when readable, otherwise inferred market | Custom PNGs, GameTDB URL selection including multi-disc variants, simulated download and offline cache | Embedded banners, database title resolution |
| All other platforms | Unimplemented | Unimplemented | Unimplemented | See [upstream targets](upstream-coverage.md) |

A six-character game ID is the current identity. The CLI does not claim a commercial title, verify a dump or uniquely identify every prototype, modification or multi-game disc. Known ambiguous prototype and Datel identifiers bypass online matching. The physical region field can group several markets.

## File formats

**RVZ on Bazzite.** On 22 December 2026, a user reported that Dolphin displayed RVZ previews automatically after installation, without manual setup. The report did not distinguish Wii from GameCube or identify which previewer and artwork source supplied the images.

**ISO on Bazzite.** A user reported working ISO previews while the installer still offered the opt-in flag. The console, MIME type and selected provider were unspecified. The new default installation still needs a desktop check.

**Tested** in a console column means that both identification and PNG rendering passed with generated input. The [v0.1.0 release](../CHANGELOG.md#v010--2026-12-22) only registered RVZ by default.

| Layout or suffix | Wii | GameCube | CLI format | Bazzite preview |
|---|---|---|---|---|
| RVZ | Tested | Tested | `rvz` | Reported, console unspecified |
| Raw ISO | Tested | Tested | `iso` | Reported before the default changed |
| Raw RVM / GCM | RVM tested | GCM tested | `iso` | Pending |
| WIA | Tested | Tested | `wia` | Pending |
| GCZ, stored or zlib block | Tested | Tested | `gcz` | Pending |
| NKit v1 ISO | Tested | Tested | `nkit.iso` | Pending |
| NKit v1 GCZ | Tested | Tested | `nkit.gcz` | Pending |
| Single-disc WBFS | Tested | Tested | `wbfs` | Pending |
| Split WBFS | First file tested | First file tested | `wbfs` when self-contained | Pending |
| Nintendo CISO / WBI | Tested | Tested | `ciso` | Pending |
| Single-file WDF v1 and v2 | Tested | Tested | `wdf` | Pending |
| Multi-title WBFS, split WDF, NASOS | Unimplemented | Unimplemented | — | — |
| TGC, DPF | — | Unimplemented | — | — |
| RPF, WAD | Unimplemented | — | — | — |

The default installer registers both RVZ names, Nintendo-specific MIME types and `application/x-nintendo-disc-container`. Generic and compressed ISO types are also enabled by default. [Installer exclusions](../README.md#choose-previews-at-install-time) apply to the shared desktop command. Use `--no-iso` to skip raw layouts or `--no-generic-iso` to release only generic registrations. A filename can affect whether a file manager invokes the helper. Only the bytes in the file establish platform and identity. Header checks cannot prove the rest of the disc is intact or playable.

## Read limits and exclusions

| Reader | Maximum requested bytes per identification | Restrictions |
|---|---|---|
| [RVZ and WIA](../tests/test_formats.py) | 4,168, typically 292 | Two SHA-1 header checks and a copied disc prefix. Market inferred from ID and revision. |
| [Raw](../tests/test_formats.py) | 140 | 128-byte header, 8-byte optional NKit marker and 4-byte region field. GCM and RVM use the raw layout. |
| [GCZ](../tests/test_gcz.py) | 76 plus one block of at most 2 MiB | Power-of-two blocks from 128 bytes, or multiples of 32 KiB. Verify Adler-32 before bounded zlib decoding. Read the NKit v1 marker and region only if present in the logical first block. |
| [WBFS](../tests/test_wbfs.py) | 4,486, typically 902 | One occupied slot, 512–4,096 byte host sectors and 512 KiB–64 MiB blocks. The mapped disc ID wins over a metadata alias. Only open the selected file. A first `.wbfs` file must contain the mapping and header. No `.wbf1` or later parts are followed. |
| [CISO and WBI](../tests/test_ciso.py) | 32,900 | Validate the 32 KiB map and require stored block zero. Infer market for a missing region block. Reject PSP CSO even though its magic also says CISO. |
| [WDF](../tests/test_wdf.py) | 3,820 | Read at most 129 chunk entries and reconstruct 128 logical bytes. Accept end tables for v1 and v2 and front tables for v2. Market inferred from ID and revision. |

These are limits on bytes requested from disc files. The operating system may perform read-ahead. NKit recognition covers the `NKIT v01` marker at offset `0x200` only. No rebuilding, payload verification, title-key access or full-image hashing is performed.

## Evidence

- [Header fixtures](../tests/fixtures.py) and the reader tests above cover both platforms, contradictory signatures, short reads, forged offsets, corrupt streams and sparse multi-gigabyte inputs.
- [CLI tests](../tests/test_cli.py) warm the cache with one simulated GameTDB response per game, then render the same game from the other containers offline. [Artwork tests](../tests/test_artwork.py) cover per-ID overrides, locale fallback, limits, eviction, cooldowns and multiple simultaneous callers.
- [Network tests](../tests/test_network.py) use simulated HTTP responses and an actual TLS handshake against a loopback server with a temporary certificate. The live GameTDB endpoint remains unverified. [PNG tests](../tests/test_images.py) exercise malformed chunks, transparency, size limits and unsafe output paths.
- [Installer tests](../tests/test_install.py) execute the installed zipapp from outside the checkout with modeled KIO arguments and an empty temporary PNG. All 22 console and filename combinations rendered from local artwork. The tests also check rollback, updates and removal. [MIME tests](../tests/test_mime.py) exercise isolated XDG databases, both RVZ names, the converter type and the optional fallback. A separate check with converter and ROM Properties XML on Debian found matches for all 22 combinations using GIO and Qt 5.15.15. Plasma 6 plugin selection is unverified. The [desktop acceptance test](dolphin.md) covers provider selection and fresh downloads.
- An isolated upgrade from the v0.1.0 tag rendered all 11 Wii filename variants offline from one previously cached RVZ cover. Configuration and existing MIME XML checksums stayed unchanged across installation and removal.
- [Desktop tests](../tests/test_desktop.py) exercise PATH detection, explicit selection, exclusions, factory failures, ownership checks and multiple targets together. A separate v0.2.0 upgrade experiment rendered all 22 samples through each of three modeled output conventions (KIO, Tumbler, COSMIC), 66 offline renders in total. Configuration, a cache marker and converter XML survived removal.
- [The test runner](../tools/desktop_test.py) produced both artwork colors and all 22 sample MIME matches using GIO in a disposable XDG home. No native Cinnamon or GNOME desktop libraries were present. The private D-Bus handoff test skipped because the runner denied socket creation.
- The candidate suite ran on Debian 13 with Python 3.12.16 / Pillow 13.0.0 and Python 3.13.5 / Pillow 11.1.0. The Python 3.11 minimum, Bazzite update persistence and native host installations of the four additional managers remain unverified.

New results should identify the environment, input type, matching evidence, image source and desktop behavior. Keep the upstream platform inventory separate from these results.

## Initial performance check for v0.1.0

On the Debian test runner with Python 3.13, the installed command took a median of about 196 ms to identify a synthetic RVZ and 313 ms to render a 128-pixel preview from a 160 × 224 local PNG. Each measurement used 12 fresh processes and included scheduling and interpreter startup. This is a preliminary result on a shared runner. Measure first-folder latency on Bazzite before calling the design fast enough for a large library. KIO can reuse completed previews without starting another process.
