"""Synthetic disc prefixes, with no playable content or commercial game data."""

import hashlib
import struct


def iso(
    game_id: str = "TEST01",
    platform: str = "wii",
    *,
    disc_number: int = 0,
    revision: int = 0,
    region_code: int | None = None,
) -> bytes:
    data = bytearray(0x80)
    if len(game_id) != 6:
        raise ValueError("Expected a six-character test ID")
    data[:6] = game_id.encode("ascii")
    data[6:8] = bytes([disc_number, revision])
    if platform == "wii":
        struct.pack_into(">I", data, 0x18, 0x5D1C9EA3)
        region_offset = 0x4E000
    elif platform == "gamecube":
        struct.pack_into(">I", data, 0x1C, 0xC2339F3D)
        region_offset = 0x458
    else:
        raise ValueError("Unknown test platform")
    if region_code is not None:
        data.extend(bytes(region_offset - len(data)))
        data.extend(region_code.to_bytes(4, "big"))
    return bytes(data)


def update_checksums(data: bytearray) -> None:
    """Recompute both header checksums after changing a test field."""
    data[0x10:0x24] = hashlib.sha1(data[0x48:], usedforsecurity=False).digest()
    data[0x34:0x48] = hashlib.sha1(data[:0x34], usedforsecurity=False).digest()


def rvz(
    game_id: str = "TEST01",
    platform: str = "wii",
    *,
    disc_number: int = 0,
    revision: int = 0,
    header_length: int = 0xDC,
) -> bytes:
    data = bytearray(0x48 + header_length)
    data[:4] = b"RVZ\x01"
    struct.pack_into(">III", data, 4, 0x01000000, 0x00030000, header_length)
    struct.pack_into(">QQ", data, 0x24, 0x80, len(data))
    disc_type = 2 if platform == "wii" else 1
    struct.pack_into(">IIII", data, 0x48, disc_type, 5, 3, 0x20000)
    data[0x58:0xD8] = iso(game_id, platform, disc_number=disc_number, revision=revision)
    update_checksums(data)
    return bytes(data)
