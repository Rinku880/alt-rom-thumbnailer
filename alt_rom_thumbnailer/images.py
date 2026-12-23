"""Bounded PNG decoding and safe thumbnail output for local files."""

import fcntl
import io
import os
import stat
import struct
import zlib
from pathlib import Path

from PIL import Image

MAX_BYTES = 4 * 1024 * 1024
_MAX_METADATA = 256 * 1024
_MAX_CHUNKS = 4096
_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_SAFE_OPEN = os.O_NOFOLLOW | os.O_NONBLOCK | os.O_NOCTTY


class InvalidImage(ValueError):
    """Unusable artwork, including unsupported or oversized input."""


def _check_size(width: int, height: int) -> None:
    if not (1 <= width <= 4096 and 1 <= height <= 4096 and width * height <= 4_000_000):
        raise InvalidImage("Invalid or oversized PNG dimensions")


def _pixel_stream(data: bytes) -> bytes:
    """Keep pixel data and transparency. Never inflate untrusted PNG metadata."""
    if not isinstance(data, bytes) or len(data) > MAX_BYTES or not data.startswith(_SIGNATURE):
        raise InvalidImage("Expected a PNG up to 4 MiB")
    view = memoryview(data)
    clean = bytearray(_SIGNATURE)
    offset = len(_SIGNATURE)
    metadata_size = 0
    seen = set()
    for _ in range(_MAX_CHUNKS):
        if offset + 12 > len(data):
            raise InvalidImage("Incomplete PNG")
        length, kind = struct.unpack_from(">I4s", data, offset)
        end = offset + length + 12
        if end > len(data) or not kind.isalpha():
            raise InvalidImage("Invalid PNG chunk")
        if not seen and kind != b"IHDR":
            raise InvalidImage("Missing PNG header")
        if kind in (b"acTL", b"fcTL", b"fdAT"):
            raise InvalidImage("Animated PNGs are unsupported")
        if kind == b"IHDR":
            if seen or length != 13:
                raise InvalidImage("Invalid PNG header")
            _check_size(*struct.unpack_from(">II", data, offset + 8))
            if data[26:28] != b"\0\0" or data[28] > 1:
                raise InvalidImage("Unsupported PNG encoding")
        elif kind in (b"PLTE", b"tRNS"):
            limit = 768 if kind == b"PLTE" else 256
            if kind in seen or b"IDAT" in seen or not 1 <= length <= limit:
                raise InvalidImage("Invalid PNG palette or transparency")
        elif kind == b"IEND":
            if length or end != len(data) or b"IDAT" not in seen:
                raise InvalidImage("Invalid PNG ending")
        elif kind != b"IDAT":
            metadata_size += length
            if not kind[:1].islower() or metadata_size > _MAX_METADATA:
                raise InvalidImage("Unknown critical chunk or excessive PNG metadata")

        # Pillow's verify() stops before IEND and cannot see removed metadata.
        if kind not in (b"IHDR", b"PLTE", b"tRNS", b"IDAT"):
            if zlib.crc32(view[offset + 4:end - 4]) != struct.unpack_from(">I", data, end - 4)[0]:
                raise InvalidImage("PNG checksum mismatch")
        if kind in (b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND"):
            clean.extend(view[offset:end])
            seen.add(kind)
        if kind == b"IEND":
            return bytes(clean)
        offset = end
    raise InvalidImage("Too many PNG chunks")


def decode(data: bytes) -> Image.Image:
    """Return fully decoded RGBA pixels independent of the source buffer."""
    png = _pixel_stream(data)
    try:
        with Image.open(io.BytesIO(png), formats=["PNG"]) as source:
            source.verify()
        with Image.open(io.BytesIO(png), formats=["PNG"]) as source:
            source.load()
            pixels = source.convert("RGBA")
            pixels.info.clear()
            return pixels
    except (OSError, ValueError, SyntaxError, struct.error, zlib.error) as error:
        raise InvalidImage("Invalid PNG artwork") from error


def read_local(path: Path) -> Image.Image:
    """Open the final component without following links or waiting for a FIFO."""
    fd = os.open(path, os.O_RDONLY | _SAFE_OPEN)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
            raise InvalidImage("Expected a regular PNG file up to 4 MiB")
        data = os.pread(fd, info.st_size + 1, 0)
        if len(data) != info.st_size:
            raise InvalidImage("Local artwork changed during read")
    finally:
        os.close(fd)
    return decode(data)


def _require_empty(info: os.stat_result) -> None:
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_nlink != 1
        or info.st_size != 0
    ):
        raise ValueError("Output must be an empty, singly linked regular file you own")


def write_png(image: Image.Image, output: Path, size: int, *, temporary: bool = False) -> None:
    """Render a PNG or fill a desktop-provided temporary file without truncation."""
    if not isinstance(image, Image.Image) or not isinstance(output, Path):
        raise ValueError("Expected an image and a local output path")
    if (not temporary and output.suffix.lower() != ".png") or type(size) is not int or not 1 <= size <= 2048:
        raise ValueError("Expected a .png output and an integer size from 1 to 2048")
    _check_size(*image.size)
    pixels = image.convert("RGBA")
    pixels.info.clear()
    pixels.thumbnail((size, size), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    pixels.save(buffer, format="PNG")

    flags = os.O_WRONLY | os.O_APPEND | _SAFE_OPEN
    expected = None
    if temporary:
        # The desktop owns this path. Never recreate a disappeared request.
        expected = output.lstat()
    else:
        try:
            fd = os.open(output, flags | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            expected = output.lstat()
    if expected is not None:
        _require_empty(expected)  # Avoid opening devices for writing.
        fd = os.open(output, flags)
    with os.fdopen(fd, "ab") as stream:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        actual = os.fstat(fd)
        _require_empty(actual)
        if expected is not None and not os.path.samestat(expected, actual):
            raise ValueError("Output changed while opening")
        stream.write(buffer.getbuffer())
