"""Read-only, bounded format probes. No filename or extension assumptions."""

import hashlib
import os
import stat
import struct
from pathlib import Path

from . import nintendo
from .identity import Game, InvalidDisc

_RVZ_MAGIC = b"RVZ\x01"
_FILE_HEADER = struct.Struct(">4sIII20sQQ20s")
_MIN_DISC_HEADER = 0xD5
_MAX_DISC_HEADER = 4096  # Normally 0xdc. Bound any forward-compatible extensions.


def _checksum(data: bytes) -> bytes:
    # RVZ uses SHA-1 for header corruption checks, not authentication.
    return hashlib.sha1(data, usedforsecurity=False).digest()


def _identify_rvz(fd: int, prefix: bytes, size: int) -> Game:
    # Dolphin's docs/WiaAndRvz.md defines two contiguous, big-endian headers.
    _, version, required, length, checksum, iso_size, stored_size, digest = (
        _FILE_HEADER.unpack(prefix)
    )
    if _checksum(prefix[:0x34]) != digest:
        raise InvalidDisc("RVZ file header checksum mismatch")
    if version < 0x00030000 or required > min(version, 0x01000000):
        raise InvalidDisc("Incompatible RVZ version")
    if stored_size != size or iso_size < nintendo.HEADER_SIZE:
        raise InvalidDisc("Inconsistent RVZ size")
    if not _MIN_DISC_HEADER <= length <= min(_MAX_DISC_HEADER, size - len(prefix)):
        raise InvalidDisc("Invalid RVZ disc header length")

    disc = os.pread(fd, length, len(prefix))
    if len(disc) != length or _checksum(disc) != checksum:
        raise InvalidDisc("Incomplete or corrupt RVZ disc header")
    disc_type, compression, _, chunk = struct.unpack_from(">IIII", disc)
    if compression not in (0, 2, 3, 4, 5):
        raise InvalidDisc("Unsupported RVZ compression")
    if disc[0xD4] > 7 or _MIN_DISC_HEADER + disc[0xD4] > length:
        raise InvalidDisc("Invalid RVZ compressor data length")
    # Power of two >= 32 KiB, or a positive multiple of a 2 MiB Wii group.
    if chunk < 0x8000 or (chunk & (chunk - 1) and chunk % 0x200000):
        raise InvalidDisc("Invalid RVZ chunk size")
    return nintendo.parse_header(disc[0x10:0x90], "rvz", disc_type=disc_type)


def identify(path: Path) -> Game:
    """Identify a regular local file. I/O errors propagate separately from InvalidDisc."""
    # O_NONBLOCK prevents waiting for a writer if the input is a named pipe.
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise InvalidDisc("Expected a regular file")
        prefix = os.pread(fd, _FILE_HEADER.size, 0)
        if len(prefix) != _FILE_HEADER.size:
            raise InvalidDisc("Truncated file header")
        if prefix.startswith(_RVZ_MAGIC):
            return _identify_rvz(fd, prefix, info.st_size)

        rest = os.pread(fd, nintendo.HEADER_SIZE - len(prefix), len(prefix))
        return nintendo.parse_header(
            prefix + rest, "iso", read_region=lambda offset: os.pread(fd, 4, offset)
        )
    finally:
        os.close(fd)
