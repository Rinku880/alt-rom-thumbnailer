"""GCZ disc identification from the first stored or zlib-compressed block."""

import os
import struct
import zlib

from . import nintendo
from .identity import Game, InvalidDisc

MAGIC = b"\x01\xc0\x0b\xb1"
_HEADER = struct.Struct("<4sIQQII")
_STORED = 1 << 63
_MAX_BLOCK = 2 * 1024**2  # Upper end of Dolphin's preferred block sizes.


def _inflate(payload: bytes, block_size: int) -> bytes:
    stream = zlib.decompressobj()
    try:
        # A single extra byte detects expansion past the declared block boundary.
        data = stream.decompress(payload, block_size + 1)
    except zlib.error as exc:
        raise InvalidDisc("Invalid GCZ compressed block") from exc
    if len(data) != block_size or not stream.eof or stream.unused_data:
        raise InvalidDisc("GCZ block length or stream boundary mismatch")
    return data


def identify(fd: int, prefix: bytes, size: int) -> Game:
    """Check only the metadata and block needed for the disc header."""
    if len(prefix) < _HEADER.size + 16:
        raise InvalidDisc("Incomplete GCZ header or block pointers")
    # NKit v1 stores a CRC patch in the subtype field. Use the inner disc magic.
    magic, _, payload_size, disc_size, block_size, count = _HEADER.unpack_from(prefix)
    if magic != MAGIC:
        raise InvalidDisc("Invalid GCZ signature")
    # Dolphin prefers powers of two. Other writers also use whole 32 KiB sectors.
    if not nintendo.HEADER_SIZE <= block_size <= _MAX_BLOCK:
        raise InvalidDisc("Unsupported GCZ block size")
    if block_size & (block_size - 1) and block_size % 0x8000:
        raise InvalidDisc("Unsupported GCZ block size")
    if disc_size < nintendo.HEADER_SIZE or count != (disc_size + block_size - 1) // block_size:
        raise InvalidDisc("Inconsistent GCZ disc size or block count")

    # Dolphin stores all little-endian u64 pointers first, then all u32 checksums.
    # Jump directly to checksum zero and block zero even on multi-gigabyte discs.
    hashes = _HEADER.size + 8 * count
    start = hashes + 4 * count
    if payload_size > size - start:
        raise InvalidDisc("Invalid GCZ table or payload size")
    first = struct.unpack_from("<Q", prefix, _HEADER.size)[0]
    if first & ~_STORED:
        raise InvalidDisc("GCZ first block must start at offset zero")
    length = payload_size
    if count > 1:
        second = struct.unpack_from("<Q", prefix, _HEADER.size + 8)[0]
        length = second & ~_STORED
    if not 0 < length <= block_size:
        raise InvalidDisc("Invalid GCZ first block length")
    if first & _STORED and length != block_size:
        raise InvalidDisc("Incorrect size for uncompressed GCZ block")
    remaining = payload_size - length
    if not count - 1 <= remaining <= (count - 1) * block_size:
        raise InvalidDisc("Inconsistent GCZ payload size")

    checksum = os.pread(fd, 4, hashes)
    payload = os.pread(fd, length, start)
    if len(payload) != length or checksum != struct.pack("<I", zlib.adler32(payload)):
        raise InvalidDisc("Incomplete or corrupt GCZ first block")
    block = payload if first & _STORED else _inflate(payload, block_size)

    # Ignore last-block padding. Never fetch a second block just for metadata.
    block = block[:disc_size]
    return nintendo.parse_header(
        block[:nintendo.HEADER_SIZE],
        "nkit.gcz" if nintendo.is_nkit(block) else "gcz",
        read_region=lambda offset: block[offset:offset + 4],
    )
