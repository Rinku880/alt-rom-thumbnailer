"""Read-only, bounded format probes. No filename or extension assumptions."""

import os
import stat
from dataclasses import replace
from pathlib import Path

from . import ciso, gcz, nintendo, wbfs, wdf, wia
from .identity import Game, InvalidDisc

_PREFIX_SIZE = 0x48  # Includes the complete WIA/RVZ file header.
_READERS = {
    wia.RVZ_MAGIC: wia.identify,
    wia.WIA_MAGIC: wia.identify,
    gcz.MAGIC: gcz.identify,
    wbfs.MAGIC: wbfs.identify,
    ciso.MAGIC: ciso.identify,
    wdf.MAGIC[:4]: wdf.identify,
}


def _raw(fd: int, prefix: bytes, size: int) -> Game:
    # GCM and ISO are names for the same raw disc layout.
    rest = os.pread(fd, nintendo.HEADER_SIZE - len(prefix), len(prefix))
    game = nintendo.parse_header(
        prefix + rest, "iso", read_region=lambda offset: os.pread(fd, 4, offset)
    )
    if size >= nintendo.NKIT_OFFSET + len(nintendo.NKIT_MARKER):
        marker = os.pread(fd, len(nintendo.NKIT_MARKER), nintendo.NKIT_OFFSET)
        if marker == nintendo.NKIT_MARKER:
            return replace(game, format="nkit.iso")
    return game


def identify(path: Path) -> Game:
    """Identify a regular local file. I/O errors propagate separately from InvalidDisc."""
    # O_NONBLOCK prevents waiting for a writer if the input is a named pipe.
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOCTTY)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise InvalidDisc("Expected a regular file")
        prefix = os.pread(fd, _PREFIX_SIZE, 0)
        # A tiny single-block GCZ can itself be shorter than a WIA header.
        if len(prefix) < 4 or len(prefix) != min(_PREFIX_SIZE, info.st_size):
            raise InvalidDisc("Truncated file header")
        reader = _READERS.get(prefix[:4], _raw)
        return reader(fd, prefix, info.st_size)
    finally:
        os.close(fd)
