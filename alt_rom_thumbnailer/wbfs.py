"""Single-disc WBFS images, including self-contained headers in split sets."""

import os
import struct

from . import nintendo
from .identity import Game, InvalidDisc

MAGIC = b"WBFS"
_HEADER = struct.Struct(">4sIBB2x")
_DISC_COPY = 0x100
_MAX_DISC_BYTES = 2 * 143432 * 0x8000  # libwbfs double-layer geometry


def _read(fd: int, length: int, offset: int) -> bytes:
    data = os.pread(fd, length, offset)
    if len(data) != length:
        raise InvalidDisc("Truncated WBFS header")
    return data


def identify(fd: int, prefix: bytes, size: int) -> Game:
    """Follow the sole occupied slot and its first logical block on this fd."""
    if len(prefix) < _HEADER.size:
        raise InvalidDisc("Incomplete WBFS header")
    magic, sectors, hd_shift, block_shift = _HEADER.unpack_from(prefix)
    if magic != MAGIC or not (9 <= hd_shift <= 12 and 19 <= block_shift <= 26):
        raise InvalidDisc("Unsupported WBFS geometry")
    hd_size = 1 << hd_shift
    block_size = 1 << block_shift
    capacity = sectors * hd_size
    blocks = capacity // block_size
    # Capacity describes the whole set. Opening sibling files during a preview
    # would give an untrusted file control over which other files to access.
    if not 2 <= blocks <= 65536 or size > capacity or size % hd_size or size < hd_size:
        raise InvalidDisc("Invalid WBFS capacity")

    slots = prefix[_HEADER.size:] + _read(fd, hd_size - len(prefix), len(prefix))
    if slots.count(0) != len(slots) - 1:
        raise InvalidDisc("Expected exactly one WBFS disc")
    slot = next(i for i, status in enumerate(slots) if status)
    # Wiimm's libwbfs reserves the high nibble for application-specific flags.
    if slots[slot] & 0x0F != 1:
        raise InvalidDisc("Invalid WBFS disc slot")

    # Each record holds a disc-header copy and one big-endian u16 per logical
    # block. The free-block bitmap at the end of block zero limits usable slots.
    record_bytes = _DISC_COPY + 2 * (_MAX_DISC_BYTES // block_size)
    stride = (record_bytes + hd_size - 1) // hd_size * hd_size
    record_offset = hd_size + slot * stride
    bitmap_offset = (block_size - blocks // 8) // hd_size * hd_size
    if record_offset + stride > bitmap_offset or record_offset + stride > size:
        raise InvalidDisc("WBFS slot is outside the management area")
    record = _read(fd, _DISC_COPY + 2, record_offset)
    copied = nintendo.parse_header(record[:nintendo.HEADER_SIZE], "wbfs")
    first = int.from_bytes(record[_DISC_COPY:], "big")
    offset = first * block_size
    if not 0 < first < blocks or offset + nintendo.HEADER_SIZE > size:
        raise InvalidDisc("WBFS disc header is unmapped or outside this file")

    # WIT allows a separate WBFS ID. Only the mapped disc supplies the game ID.
    # Both region fields fit in even the smallest supported allocation block.
    def read_region(position: int) -> bytes:
        if offset + position + 4 > size:
            return b""
        return _read(fd, 4, offset + position)

    header = _read(fd, nintendo.HEADER_SIZE, offset)
    game = nintendo.parse_header(header, "wbfs", read_region=read_region)
    if copied.platform != game.platform:
        raise InvalidDisc("Conflicting WBFS platform signatures")
    return game
