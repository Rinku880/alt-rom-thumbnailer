"""WIA and RVZ store the original disc prefix in a shared two-header layout."""

import hashlib
import os
import struct

from . import nintendo
from .identity import Game, InvalidDisc

WIA_MAGIC = b"WIA\x01"
RVZ_MAGIC = b"RVZ\x01"
_FILE_HEADER = struct.Struct(">4sIII20sQQ20s")
_MIN_DISC_HEADER = 0xD5
_MAX_DISC_HEADER = 4096  # Normally 0xdc. Bound any forward-compatible extensions.


def _checksum(data: bytes) -> bytes:
    # Both formats specify SHA-1 for header corruption checks.
    return hashlib.sha1(data, usedforsecurity=False).digest()


def identify(fd: int, prefix: bytes, size: int) -> Game:
    """Verify the uncompressed headers without reading any payload groups."""
    if len(prefix) < _FILE_HEADER.size:
        raise InvalidDisc("Truncated WIA/RVZ file header")
    magic, version, required, length, checksum, iso_size, stored_size, digest = (
        _FILE_HEADER.unpack_from(prefix)
    )
    if magic == WIA_MAGIC:
        name, oldest, methods = "WIA", 0x00080000, (0, 1, 2, 3, 4)
    elif magic == RVZ_MAGIC:
        name, oldest, methods = "RVZ", 0x00030000, (0, 2, 3, 4, 5)
    else:
        raise InvalidDisc("Invalid WIA/RVZ signature")
    if _checksum(prefix[:0x34]) != digest:
        raise InvalidDisc(f"{name} file header checksum mismatch")
    if version < oldest or required > min(version, 0x01000000):
        raise InvalidDisc(f"Incompatible {name} version")
    if stored_size != size or iso_size < nintendo.HEADER_SIZE:
        raise InvalidDisc(f"Inconsistent {name} size")
    if not _MIN_DISC_HEADER <= length <= min(_MAX_DISC_HEADER, size - _FILE_HEADER.size):
        raise InvalidDisc(f"Invalid {name} disc header length")

    disc = os.pread(fd, length, _FILE_HEADER.size)
    if len(disc) != length or _checksum(disc) != checksum:
        raise InvalidDisc(f"Incomplete or corrupt {name} disc header")
    disc_type, compression, _, chunk = struct.unpack_from(">IIII", disc)
    if compression not in methods:
        raise InvalidDisc(f"Unsupported {name} compression")
    if disc[0xD4] > 7 or _MIN_DISC_HEADER + disc[0xD4] > length:
        raise InvalidDisc(f"Invalid {name} compressor data length")
    # WIA requires whole 2 MiB Wii groups. RVZ also permits smaller powers of two.
    rvz_chunk = magic == RVZ_MAGIC and chunk >= 0x8000 and chunk & (chunk - 1) == 0
    if not chunk or (chunk % 0x200000 and not rvz_chunk):
        raise InvalidDisc(f"Invalid {name} chunk size")
    return nintendo.parse_header(disc[0x10:0x90], name.lower(), disc_type=disc_type)
