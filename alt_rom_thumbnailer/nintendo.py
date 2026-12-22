"""Disc headers shared by Wii and GameCube containers."""

from collections.abc import Callable

from .identity import Game, InvalidDisc, decode_id6, infer_market

HEADER_SIZE = 0x80
NKIT_OFFSET = 0x200
NKIT_MARKER = b"NKIT v01"
_REGIONS = {0: "Japan", 1: "USA", 2: "PAL", 3: "World", 4: "Korea"}


def is_nkit(data: bytes) -> bool:
    """NKit v1 preserves the disc header and adds a marker in the boot area."""
    return data.startswith(NKIT_MARKER, NKIT_OFFSET)


def parse_header(
    header: bytes,
    container: str,
    *,
    disc_type: int = 0,
    read_region: Callable[[int], bytes] | None = None,
) -> Game:
    """Check disc magic independently of any outer container's type hint."""
    if len(header) != HEADER_SIZE:
        raise InvalidDisc("Incomplete Nintendo disc header")
    wii = header[0x18:0x1C] == b"\x5d\x1c\x9e\xa3"
    gamecube = header[0x1C:0x20] == b"\xc2\x33\x9f\x3d"
    if wii == gamecube:
        raise InvalidDisc("Missing or ambiguous Nintendo disc signature")
    if disc_type not in (0, 2 if wii else 1):
        raise InvalidDisc("Disc type conflicts with Nintendo disc signature")

    platform = "wii" if wii else "gamecube"
    game_id = decode_id6(header[:6])
    disc_number, revision = header[6:8]

    # Some containers expose only the first 128 logical bytes.
    if read_region is not None:
        raw = read_region(0x4E000 if wii else 0x458)
        if len(raw) == 4:
            region = _REGIONS.get(int.from_bytes(raw, "big"))
            if region is not None:
                return Game(platform, container, game_id, region, disc_number, revision, "disc")

    market = infer_market(game_id, platform, revision)
    return Game(platform, container, game_id, market, disc_number, revision)
