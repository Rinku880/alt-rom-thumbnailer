"""Synthetic disc prefixes, with no playable content or commercial game data."""

import hashlib
import struct
import zlib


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


def wia(
    game_id: str = "TSTP01",
    platform: str = "wii",
    *,
    disc_number: int = 0,
    revision: int = 0,
) -> bytes:
    data = bytearray(rvz(game_id, platform, disc_number=disc_number, revision=revision))
    data[:4] = b"WIA\x01"
    struct.pack_into(">I", data, 8, 0x01000000)
    struct.pack_into(">III", data, 0x4C, 2, 6, 0x200000)
    update_checksums(data)
    return bytes(data)


def nkit_iso(game_id: str = "TSTP01", platform: str = "wii") -> bytes:
    return iso(game_id, platform).ljust(0x200, b"\0") + b"NKIT v01"


def ciso(
    game_id: str = "TSTP01",
    platform: str = "wii",
    *,
    block_size: int = 0x8000,
    region_code: int | None = None,
    disc_number: int = 0,
    revision: int = 0,
) -> bytes:
    """Keep block zero plus the region block when needed. Omit intervening blocks."""
    header = bytearray(0x8000)
    struct.pack_into("<4sI", header, 0, b"CISO", block_size)
    header[8] = 1
    data = bytearray(block_size)
    data[:128] = iso(game_id, platform, disc_number=disc_number, revision=revision)
    offset = 0x4E000 if platform == "wii" else 0x458
    if offset < block_size:
        struct.pack_into(">I", data, offset, 0xFFFFFFFF if region_code is None else region_code)
    elif region_code is not None:
        header[8 + offset // block_size] = 1
        data.extend(bytes(block_size))
        struct.pack_into(">I", data, block_size + offset % block_size, region_code)
    return bytes(header + data)


def pack_gcz(
    blocks: list[tuple[bytes, bool]], disc_size: int, block_size: int = 16384, subtype: int = 1,
) -> bytes:
    offsets, hashes, data = bytearray(), bytearray(), bytearray()
    for payload, stored in blocks:
        offsets.extend(struct.pack("<Q", len(data) | (int(stored) << 63)))
        hashes.extend(struct.pack("<I", zlib.adler32(payload)))
        data.extend(payload)
    header = struct.pack("<IIQQII", 0xB10BC001, subtype, len(data), disc_size, block_size, len(blocks))
    return header + offsets + hashes + data


def gcz(
    game_id: str = "TSTP01",
    platform: str = "wii",
    *,
    stored: bool = False,
    block_size: int = 16384,
    nkit: bool = False,
    region_code: int | None = None,
    disc_number: int = 0,
    revision: int = 0,
) -> bytes:
    """Pad the last block as Dolphin does, preserving the original disc size."""
    data = iso(game_id, platform, disc_number=disc_number, revision=revision, region_code=region_code)
    subtype = int(platform == "wii")
    if nkit:
        data = data.ljust(0x200, b"\0")[:0x200] + b"NKIT v01" + data[0x208:]
        subtype = 0x1BADC0DE  # Arbitrary CRC patch as used by NKit v1.
    blocks = []
    for offset in range(0, len(data), block_size):
        block = data[offset:offset + block_size].ljust(block_size, b"\0")
        blocks.append((block if stored else zlib.compress(block), stored))
    return pack_gcz(blocks, len(data), block_size, subtype)


WBFS_BLOCK = 2 * 1024**2


def wbfs(
    game_id: str = "TSTP01",
    platform: str = "wii",
    *,
    slot: int = 0,
    first: int = 1,
    hd_shift: int = 9,
    region_code: int | None = None,
    disc_number: int = 0,
    revision: int = 0,
    alias: str | None = None,
) -> bytes:
    """Return a single-disc fixture using 2 MiB WBFS allocation blocks."""
    data = bytearray((first + 1) * WBFS_BLOCK)
    struct.pack_into(">4sIBBBB", data, 0, b"WBFS", len(data) >> hd_shift, hd_shift, 21, 1, 0)
    data[12 + slot] = 1
    # Independent reference strides for the two geometries exercised below.
    record = (1 << hd_shift) + slot * {9: 0x2600, 12: 0x3000}[hd_shift]
    copy = iso(alias or game_id, platform, disc_number=disc_number, revision=revision)
    data[record:record + len(copy)] = copy
    struct.pack_into(">H", data, record + 0x100, first)
    disc = iso(
        game_id, platform, disc_number=disc_number, revision=revision,
        region_code=0xFFFFFFFF if region_code is None else region_code,
    )
    data[first * WBFS_BLOCK:first * WBFS_BLOCK + len(disc)] = disc
    return bytes(data)


WDF_MAGIC = b"WII\x01DISC"


def pack_wdf(chunks, *, version=2, front=False, image_size=0x8000):
    start = 512 if front else 56
    data = bytearray()
    table = bytearray(WDF_MAGIC)
    for logical, chunk in chunks:
        if version == 1:
            table.extend(bytes(4))  # obsolete split index
        table.extend(struct.pack(">QQQ", logical, start + len(data), len(chunk)))
        data.extend(chunk)
    info = (0, 0, 1) if version == 1 else (56, 512 if front else 0, 2)
    header = WDF_MAGIC + struct.pack(">IIII", version, *info)
    header += struct.pack(">QQIIQ", image_size, len(data), 0, len(chunks), 56 if front else start + len(data))
    if front:
        return (header + table).ljust(start, b"\0") + data
    return header + data + table


def wdf(
    game_id: str = "TSTP01",
    platform: str = "wii",
    *,
    disc_number: int = 0,
    revision: int = 0,
    version: int = 2,
    front: bool = False,
) -> bytes:
    disc = iso(game_id, platform, disc_number=disc_number, revision=revision)
    return pack_wdf([(0, disc.ljust(512 if front else 128, b"\0"))], version=version, front=front)


def samples(game_id: str, platform: str):
    """Yield a filename suffix, expected format label and synthetic image."""
    yield "rvz", "rvz", rvz(game_id, platform)
    yield "iso", "iso", iso(game_id, platform)
    yield "gcm" if platform == "gamecube" else "rvm", "iso", iso(game_id, platform)
    yield "wia", "wia", wia(game_id, platform)
    yield "wbfs", "wbfs", wbfs(game_id, platform)
    yield "gcz", "gcz", gcz(game_id, platform)
    yield "ciso", "ciso", ciso(game_id, platform)
    yield "wbi", "ciso", ciso(game_id, platform)
    yield "wdf", "wdf", wdf(game_id, platform)
    yield "nkit.iso", "nkit.iso", nkit_iso(game_id, platform)
    yield "nkit.gcz", "nkit.gcz", gcz(game_id, platform, nkit=True)
