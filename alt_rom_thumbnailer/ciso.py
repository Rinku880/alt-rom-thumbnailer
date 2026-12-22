"""Sparse Wii and GameCube CISO images, including WIT and loader copies."""

import os

from . import nintendo
from .identity import Game, InvalidDisc

MAGIC = b"CISO"
_HEADER_SIZE = 0x8000
_MAP_SIZE = _HEADER_SIZE - 8
_SECTOR_SIZE = 0x8000
_MAX_BLOCK_SIZE = 0x80000000  # WIT's largest supported chunk.


def identify(fd: int, prefix: bytes, size: int) -> Game:
    """Validate the fixed block map and read only the required disc fields."""
    if not prefix.startswith(MAGIC) or not 8 <= len(prefix) <= _HEADER_SIZE:
        raise InvalidDisc("Invalid CISO prefix")
    # PSP CSO also starts with CISO, but stores a header length here (often 24).
    # WIT permits sector multiples which need not be powers of two.
    block_size = int.from_bytes(prefix[4:8], "little")
    if not 0 < block_size <= _MAX_BLOCK_SIZE or block_size % _SECTOR_SIZE:
        raise InvalidDisc("Invalid Nintendo CISO block size")

    block_map = prefix[8:] + os.pread(fd, _HEADER_SIZE - len(prefix), len(prefix))
    present = block_map.count(1)
    if present + block_map.count(0) != _MAP_SIZE or block_map[0] != 1:
        raise InvalidDisc("Invalid CISO block map or missing disc header")
    # Lossless NKit writers can append metadata after the final stored block.
    if _HEADER_SIZE + present * block_size > size:
        raise InvalidDisc("Truncated CISO data")

    def read_region(offset: int) -> bytes:
        logical, within = divmod(offset, block_size)
        if not block_map[logical]:
            # A sparse hole has no region evidence. Zero would imply Japan.
            return b""
        physical = block_map.count(1, 0, logical)
        region = os.pread(fd, 4, _HEADER_SIZE + physical * block_size + within)
        if len(region) != 4:
            raise InvalidDisc("Incomplete CISO region")
        return region

    header = os.pread(fd, nintendo.HEADER_SIZE, _HEADER_SIZE)
    return nintendo.parse_header(header, "ciso", read_region=read_region)
