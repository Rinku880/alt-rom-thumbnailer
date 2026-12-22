"""GCZ block tables, read budgets and corrupt stream handling."""

import os
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

from alt_rom_thumbnailer import gcz as reader
from alt_rom_thumbnailer.identity import Game, InvalidDisc
from tests.fixtures import gcz, iso, pack_gcz


class GCZTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "misleading.bin"

    def probe(self, data):
        self.path.write_bytes(data)
        with self.path.open("rb") as stream:
            return reader.identify(stream.fileno(), stream.read(72), len(data))

    def test_both_consoles_and_encodings(self):
        for platform in ("wii", "gamecube"):
            for stored in (False, True):
                with self.subTest(platform=platform, stored=stored):
                    data = gcz("TSTP01", platform, stored=stored, disc_number=1, revision=7)
                    self.assertEqual(self.probe(data), Game(platform, "gcz", "TSTP01", "PAL", 1, 7))
                    self.assertEqual(self.path.read_bytes(), data)

    def test_first_block_region_and_id_fallback(self):
        for platform, size in (("gamecube", 16384), ("wii", 524288)):
            game = self.probe(gcz(platform=platform, block_size=size, region_code=1))
            self.assertEqual((game.region_source, game.region), ("disc", "USA"))
        # A physical region word in a later block should never be fetched.
        game = self.probe(gcz(platform="wii", block_size=131072, region_code=1))
        self.assertEqual((game.region_source, game.region), ("id", "PAL"))

    def test_block_size_limits(self):
        for size in (128, 3 * 0x8000, 2 * 1024**2):
            for stored in (False, True):
                with self.subTest(size=size, stored=stored):
                    game = self.probe(gcz(block_size=size, stored=stored))
                    self.assertEqual(game.game_id, "TSTP01")

    def test_nkit_marker_and_unreliable_subtype(self):
        for platform in ("wii", "gamecube"):
            for stored in (False, True):
                with self.subTest(platform=platform, stored=stored):
                    data = gcz(platform=platform, stored=stored, nkit=True)
                    self.assertEqual(self.probe(data), Game(platform, "nkit.gcz", "TSTP01", "PAL", 0, 0))
        patched = bytearray(gcz(platform="wii"))
        struct.pack_into("<I", patched, 4, 0)  # Conflicting subtype, valid Wii magic.
        self.assertEqual(self.probe(patched).platform, "wii")
        other = iso().ljust(0x200, b"\0") + b"NKIT v02"
        data = pack_gcz([(zlib.compress(other.ljust(16384, b"\0")), False)], len(other))
        self.assertEqual(self.probe(data).format, "gcz")

    def test_padding_cannot_supply_a_marker_or_region(self):
        data = bytearray(gcz(platform="gamecube", nkit=True, region_code=1))
        struct.pack_into("<Q", data, 16, 0x200)
        self.assertEqual(self.probe(data), Game("gamecube", "gcz", "TSTP01", "PAL", 0, 0))

    def test_second_block_storage_bit_and_unrelated_data(self):
        for first_stored in (False, True):
            for second_stored in (False, True):
                data = iso().ljust(16384, b"\0")
                first = data if first_stored else zlib.compress(data)
                second = bytes(16384) if second_stored else zlib.compress(bytes(16384))
                encoded = pack_gcz([(first, first_stored), (second, second_stored)], 32768)
                self.assertEqual(self.probe(encoded).game_id, "TEST01")

    def test_header_and_table_bounds(self):
        for offset, fmt, value in (
            (0, "I", 0), (8, "Q", 0), (8, "Q", 2**64 - 1), (16, "Q", 127),
            (16, "Q", 16385), (24, "I", 0), (24, "I", 64), (24, "I", 16385),
            (24, "I", 2**22), (28, "I", 0), (28, "I", 2**32 - 1), (32, "Q", 1),
            (32, "Q", 1 << 63),  # A stored block must span the full block size.
        ):
            data = bytearray(gcz())
            struct.pack_into("<" + fmt, data, offset, value)
            with self.subTest(offset=offset, value=value), self.assertRaises(InvalidDisc):
                self.probe(data)
        for data in (gcz()[:31], gcz()[:39], gcz()[:-1]):
            with self.assertRaises(InvalidDisc):
                self.probe(data)

    def test_invalid_second_pointer(self):
        for value in (0, 0x4001, 1 << 63, 2**64 - 1):
            data = bytearray(gcz(region_code=1))
            struct.pack_into("<Q", data, 40, value)
            with self.subTest(value=value), self.assertRaises(InvalidDisc):
                self.probe(data)

    def test_checksum_is_checked_before_inflate(self):
        for stored in (False, True):
            for index in (40, -1):
                data = bytearray(gcz(stored=stored))
                data[index] ^= 0x80
                with patch("zlib.decompressobj") as inflater, self.assertRaises(InvalidDisc):
                    self.probe(data)
                inflater.assert_not_called()

    def test_concurrent_truncation(self):
        data = gcz(stored=True)
        for length in (42, len(data) - 1):
            self.path.write_bytes(data[:length])
            with self.path.open("rb") as stream, self.assertRaises(InvalidDisc):
                reader.identify(stream.fileno(), data[:72], len(data))

    def test_rejects_bad_zlib_streams_with_valid_outer_checksum(self):
        data = iso().ljust(16384, b"\0")
        encoded = zlib.compress(data)
        for payload in (
            b"not compressed" * 10,
            encoded[:-1],
            encoded + b"trailing",
            encoded + encoded,
            zlib.compress(data[:-1]),
            zlib.compress(data.ljust(2**22, b"\0")),
        ):
            with self.subTest(length=len(payload)), self.assertRaises(InvalidDisc):
                self.probe(pack_gcz([(payload, False)], len(data)))

    def test_requires_inner_magic_and_id(self):
        for prefix in (bytes(128), iso("TST/01")):
            with self.assertRaises(InvalidDisc):
                self.probe(pack_gcz([(prefix.ljust(16384, b"\0"), True)], len(prefix)))

    def test_sparse_disc_reads_only_one_checksum_and_one_stored_block(self):
        size = 5 * 1024**3
        block_size = 131072
        count = size // block_size
        hashes = 32 + 8 * count
        start = hashes + 4 * count
        block = iso().ljust(block_size, b"\0")
        with self.path.open("w+b") as f:
            f.write(struct.pack("<IIQQII", 0xB10BC001, 1, size, size, block_size, count))
            f.write(struct.pack("<QQ", 1 << 63, (1 << 63) | block_size))
            f.seek(hashes)
            f.write(struct.pack("<I", zlib.adler32(block)))
            f.seek(start)
            f.write(block)
            f.truncate(start + size)
            f.seek(0)
            prefix = f.read(72)
            with patch("os.pread", wraps=os.pread) as read:
                self.assertEqual(reader.identify(f.fileno(), prefix, start + size).game_id, "TEST01")
            self.assertEqual([call.args[1:] for call in read.call_args_list], [(4, hashes), (block_size, start)])
