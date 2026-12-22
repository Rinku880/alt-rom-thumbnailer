"""Sparse WDF v1 and v2 images as documented at https://wit.wiimm.de/info/wdf.html."""

import os
import struct

from . import nintendo
from .identity import Game, InvalidDisc

MAGIC = b"WII\x01DISC"
_HEADER = struct.Struct(">8sIIIIQQIIQ")
_CHUNKS = {1: struct.Struct(">4xQQQ"), 2: struct.Struct(">QQQ")}


def identify(fd: int, prefix: bytes, size: int) -> Game:
    """Reconstruct just the logical disc header from a single WDF file."""
    if len(prefix) < _HEADER.size:
        raise InvalidDisc("Incomplete WDF header")
    magic, version, head_size, align, compat, image_size, stored, reserved, count, table = (
        _HEADER.unpack_from(prefix)
    )
    if magic != MAGIC or version not in _CHUNKS:
        raise InvalidDisc("Invalid WDF signature or version")
    if version == 2:
        if head_size != _HEADER.size or compat != 2 or reserved:
            raise InvalidDisc("Invalid WDF v2 header")
    elif head_size != _HEADER.size:
        # Older v1 writers used these fields for an abandoned split-file scheme.
        align = 0
    if align > 1 << 30 or align & (align - 1):
        raise InvalidDisc("Invalid WDF alignment")
    if image_size < nintendo.HEADER_SIZE or not count or table < _HEADER.size:
        raise InvalidDisc("Invalid WDF size or chunk table")

    entry = _CHUNKS[version]
    table_end = table + len(MAGIC) + count * entry.size
    if version == 2 and table == _HEADER.size:
        # WIT may fit the table in the alignment padding before the data.
        start, end = max(table_end, align), size
    elif table_end == size:
        start, end = _HEADER.size, table
    else:
        raise InvalidDisc("Missing or misplaced WDF chunk table")
    if not 0 < stored <= end - start:
        raise InvalidDisc("Invalid or incomplete WDF data area")

    # Each nonempty entry advances the logical offset by at least one byte.
    # One extra entry catches overlap even for a header split into single bytes.
    length = len(MAGIC) + min(count, nintendo.HEADER_SIZE + 1) * entry.size
    records = os.pread(fd, length, table)
    if len(records) != length or not records.startswith(MAGIC):
        raise InvalidDisc("Invalid WDF chunk table signature or length")

    header = bytearray(nintendo.HEADER_SIZE)  # Sparse gaps represent zeroes.
    limit = (image_size + align - 1) & -align if align else image_size
    previous_end = 0
    for index, (logical, offset, span) in enumerate(entry.iter_unpack(records[len(MAGIC):])):
        # WIT can append an empty chunk at EOF to mark a trailing hole.
        if not span and (index != count - 1 or logical != image_size):
            raise InvalidDisc("Unexpected empty WDF chunk")
        if logical < previous_end or logical + span > limit:
            raise InvalidDisc("Overlapping or out-of-range WDF logical chunks")
        if offset < start or offset + span > end or span > stored:
            raise InvalidDisc("WDF chunk outside the data area")
        previous_end = logical + span
        if logical < len(header):
            needed = min(span, len(header) - logical)
            data = os.pread(fd, needed, offset)
            if len(data) != needed:
                raise InvalidDisc("Incomplete WDF disc header")
            header[logical:logical + needed] = data
    return nintendo.parse_header(bytes(header), "wdf")
