# Platform inventory for long-term planning

This is a research baseline for **GerbilSoft ROM Properties** at
[e01624b, 20 December 2026][snapshot]. Every row below describes upstream.
Only the project's own compatibility matrix records what alt-rom-thumbnailer
has implemented and tested.

The [upstream changelog][news] dates v2.9 to 13 September 2026. Its v3.0
section is still in development at this revision. A Bazzite image may ship a
different build. The [file support tables][readme], [parser registry][factory]
and [thumbnail MIME list][thumb] answer different questions. For example, the
registry contains an Atari 7800 parser even though the summary table omits it.
Saturn appears in both MIME lists, but its parser lacks the thumbnail flag.
The inventory uses parser and format evidence alongside the published tables.

## What matters for Dolphin and RVZ

- ROM Properties added RVZ header recognition in v1.6. Its [disc parser][gc]
  reads the copied header at `0x58` for WIA and RVZ. This provides a game ID
  for online lookups. Its embedded GameCube banner path skips both containers.
  A GameCube banner in a raw image therefore says little about RVZ support.
- The [MIME package][mime] assigns `*.rvz` and the `RVZ\x01` signature to
  `application/x-rvz-image`, a child of `application/x-wii-rom` even for
  GameCube files. The [KF6 plugin metadata][kf6] is [built][build] from a
  list containing `application/x-rvz-image` and both consoles' raw image
  types. A local `application/x-rvz` registration is a distinct name unless
  the local MIME database relates them. Handle both names and identify the
  actual console from bytes. Changing the user's conversion action or its
  MIME definition would risk breaking an independent workflow.
- The [v3.0 development notes][news] describe raw ISO MIME priority changes
  and a little-endian disc reading fix affecting v2.8–2.9. Neither establishes
  why a particular machine fails to show RVZ previews. Check the detected
  MIME type, enabled previewers, header result and artwork availability separately.

## Console and computer targets

Formats are representative inputs to investigate individually. Artwork columns
describe upstream mechanisms where documented. A dash means no mechanism was
identified for the listed input. Availability varies by title, package variant
and build.

| Platform | Inputs to distinguish | Embedded artwork | External artwork |
|---|---|---|---|
| Nintendo GameCube | Raw GCM/ISO, RVZ, WIA | Banner on readable discs | Cover, disc |
| Nintendo Wii | Raw ISO/RVM, RVZ, WIA, WBFS including split images | — | Cover, disc |
| Nintendo Wii channels | WAD | Some DLC | Cover, title screen |
| Nintendo Wii U | WUD, WUX, NUS packages, extracted titles | Package icon | Cover, disc |
| NES / Famicom / Disk System | iNES, NES 2.0, TNES, FDS, QD, TDS | — | Title screen |
| Super NES / Super Famicom | SFC, SMC, Satellaview BS, Sufami Turbo ST | — | Title screen |
| Nintendo 64 | Z64, V64, N64 byte orders | — | — |
| iQue Player | CMD content metadata and DAT tickets | Icon, banner | — |
| Sega Master System / Game Gear | SMS, GG with a TMR SEGA header | — | — |
| Mega Drive / Genesis, Mega CD / Sega CD, 32X, Pico | Cartridge, interleaved SMD, disc tracks | — | Title screen |
| Sega Saturn | 2048-byte ISO and 2352-byte raw tracks | — | — |
| Sega Dreamcast | GDI with tracks, CDI, ISO, BIN | Media image | — |
| PlayStation | ISO, BIN, IMG and separately PS-X EXE | — | Disc covers |
| PlayStation 2 | ISO, BIN, IMG | — | Disc covers |
| Xbox | XGD1, XISO, XBE | Icon | — |
| Xbox 360 | XGD2/XGD3, XEX, STFS | Icon | — |
| Atari 7800 | A78 header | — | — |
| ColecoVision | COL | — | — |
| Intellivision | INT, ITV | — | — |
| Commodore 64 / 128, CBM-II, VIC-20, Plus/4 | VICE CRT cartridges | — | Title screens documented for C64/128 |

Other variants in the [GameCube/Wii parser][variants] include CISO, GCZ, TGC,
NASOS (`.iso.dec`), DPF and RPF. Track them separately.
The [upstream lookup code][urls] excludes TGC from
external matching because its IDs can collide. For Wii U, [WUA][news] is a
v3.0 development addition that depends on a C++20 build with ZArchive and
can contain multiple titles.

## Handheld and mobile targets

| Platform | Inputs to distinguish | Embedded artwork | External artwork |
|---|---|---|---|
| Nintendo Game Boy / Color, Super Game Boy | GB, GBC, SGB, GBX, Analogue Pocket variants | — | Title screen |
| Game Boy Advance | GBA, AGB, multiboot | — | Title screen |
| Nintendo DS / DSi | NDS, DSi, IDS, SRL | Icon | Cover, box |
| Nintendo DSi | Development TAD only, partial parser | — | — |
| Nintendo 3DS | CCI/3DS, CIA, NCCH/CXI, 3DSX | Icon where accessible | Cover, box |
| Nintendo Virtual Boy | VB | — | — |
| Pokémon Mini | MIN | — | — |
| Atari Lynx | LNX, LYX | — | — |
| Bandai WonderSwan / Color | WS, WSC | — | Title screen |
| Pocket Challenge V2 | PC2 via [WonderSwan parser][ws] | — | Missing publisher/game IDs prevent matching |
| Neo Geo Pocket / Color | NGP, NGC, NGPC | — | Title screen |
| Sony PSP | UMD ISO, CISO v1/v2, ZISO, JISO, DAX | Icon, banner | — |
| Tiger game.com | BIN, TGC | Icon | — |
| Android | APK | Icon | — |
| Java ME | MIDlet JAR, separate JAD descriptor | Icon from archive | — |
| Palm OS | PRC | Icon | — |

## Scope and evidence

Commodore DOS images and CD-i media also appear under [generic media][readme].
Evaluate them as game targets only with a reliable title identifier. Standalone
saves, firmware, animation files such as Flipnote, metadata such as PARAM.SFO,
amiibo, badges, generic executables, audio and textures do not establish another
supported game platform. A MIME entry alone is especially weak evidence for
overloaded suffixes such as `.bin`, `.iso` or `.tgc`.

For each new target, record the platform, container, byte layout, identity
source, artwork path and desktop result separately. Include a positive fixture
and a conflicting or malformed one before promoting a format. Recheck the
[non-thumbnail list][other] and parser flags when refreshing this baseline.

Upstream documents [GPLv2 and build-specific licensing][license]. The links
serve as references. This inventory introduces no upstream code, artwork,
database or runtime dependency.

[snapshot]: https://github.com/GerbilSoft/rom-properties/tree/e01624b86b6a766012cd9342eade045936782b2e
[readme]: https://github.com/GerbilSoft/rom-properties/blob/e01624b86b6a766012cd9342eade045936782b2e/README.md#current-file-support-level
[news]: https://github.com/GerbilSoft/rom-properties/blob/e01624b86b6a766012cd9342eade045936782b2e/NEWS.md
[factory]: https://github.com/GerbilSoft/rom-properties/blob/e01624b86b6a766012cd9342eade045936782b2e/src/libromdata/RomDataFactory.cpp#L284-L421
[thumb]: https://github.com/GerbilSoft/rom-properties/blob/e01624b86b6a766012cd9342eade045936782b2e/xdg/mime.thumbnail.types
[other]: https://github.com/GerbilSoft/rom-properties/blob/e01624b86b6a766012cd9342eade045936782b2e/xdg/mime.no-thumbnail.types
[gc]: https://github.com/GerbilSoft/rom-properties/blob/e01624b86b6a766012cd9342eade045936782b2e/src/libromdata/Console/GameCube.cpp#L943-L992
[variants]: https://github.com/GerbilSoft/rom-properties/blob/e01624b86b6a766012cd9342eade045936782b2e/src/libromdata/Console/GameCube.cpp#L267-L306
[urls]: https://github.com/GerbilSoft/rom-properties/blob/e01624b86b6a766012cd9342eade045936782b2e/src/libromdata/Console/GameCube.cpp#L2078-L2266
[mime]: https://github.com/GerbilSoft/rom-properties/blob/e01624b86b6a766012cd9342eade045936782b2e/xdg/rom-properties.xml#L342-L435
[kf6]: https://github.com/GerbilSoft/rom-properties/blob/e01624b86b6a766012cd9342eade045936782b2e/src/kde/kf6/RomThumbnailCreator.json.in
[build]: https://github.com/GerbilSoft/rom-properties/blob/e01624b86b6a766012cd9342eade045936782b2e/src/kde/kf6/CMakeLists.txt#L325-L363
[ws]: https://github.com/GerbilSoft/rom-properties/blob/e01624b86b6a766012cd9342eade045936782b2e/src/libromdata/Handheld/WonderSwan.cpp#L714-L720
[license]: https://github.com/GerbilSoft/rom-properties/blob/e01624b86b6a766012cd9342eade045936782b2e/README.md#license
