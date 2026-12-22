"""Synthetic Nintendo CISO headers and sparse disc probes."""

import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from alt_rom_thumbnailer import ciso as reader
from alt_rom_thumbnailer.identity import Game, InvalidDisc
from tests.fixtures import ciso


class CisoTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(root) / "not-the-format.iso"

    def probe(self, data, *, size=None):
        with self.path.open("wb") as file:
            file.write(data)
            if size is not None:
                file.truncate(size)
        with self.path.open("rb") as file:
            fd = file.fileno()
            return reader.identify(fd, os.pread(fd, 72, 0), os.fstat(fd).st_size)

    def test_loader_block_and_wit_sector_multiples(self):
        for platform in ("wii", "gamecube"):
            for block_size in (0x8000, 3 * 0x8000, 2 * 1024**2):
                with self.subTest(platform=platform, block_size=block_size):
                    image = ciso("AAAE02", platform, block_size=block_size,
                                 region_code=2, disc_number=1, revision=7)
                    self.assertEqual(self.probe(image), Game(platform, "ciso", "AAAE02", "PAL", 1, 7, "disc"))
                    self.assertEqual(self.path.read_bytes(), image)

    def test_sparse_region_not_mistaken_for_japan(self):
        # A hole in logical block 9 and a valid block after it.
        image = bytearray(ciso("TSTE01"))
        image[8 + 10] = 1
        image.extend(bytes(0x8000))
        game = self.probe(image)
        self.assertEqual((game.region, game.region_source), ("USA", "id"))

    def test_trailing_metadata_does_not_change_identity(self):
        image = ciso("TSTJ01", "gamecube")
        self.assertEqual(self.probe(image + b"NKIT  v2" + bytes(64)), self.probe(image))

    def test_reject_psp_cso_even_with_nintendo_payload(self):
        image = bytearray(ciso())
        for header_size in (0x18, 0, 0x8000):
            struct.pack_into("<4sIQIBB2x", image, 0, b"CISO", header_size, 0x40000000, 2048, 1, 0)
            with self.subTest(header_size=header_size), self.assertRaises(InvalidDisc):
                self.probe(image)

    def test_invalid_block_size_and_little_endian(self):
        image = bytearray(ciso())
        for size in (0, 2048, 0x8001, 0x80008000, 0xFFFFFFFF):
            struct.pack_into("<I", image, 4, size)
            with self.subTest(size=size), self.assertRaises(InvalidDisc):
                self.probe(image)
        struct.pack_into(">I", image, 4, 0x200000)
        with self.assertRaises(InvalidDisc):
            self.probe(image)

    def test_invalid_map_and_truncation(self):
        image = ciso()
        for offset, value in ((8, 0), (8, 2), (25, 255), (0x7FFF, 2), (0x7FFF, 1)):
            data = bytearray(image)
            data[offset] = value
            with self.subTest(offset=offset, value=value), self.assertRaises(InvalidDisc):
                self.probe(data)
        for length in (4, 72, 0x7FFF, 0x8000 + 128, len(image) - 1):
            with self.subTest(length=length), self.assertRaises(InvalidDisc):
                self.probe(image[:length])

    def test_short_reads_after_size_check(self):
        image = ciso(region_code=1)
        pread = os.pread

        def partial(fd, count, offset):
            return pread(fd, count - 1 if offset == short_offset else count, offset)

        # Map, disc header, and Wii region in the second stored block.
        for short_offset in (72, 0x8000, 0x10000 + 0x6000):
            with self.subTest(offset=short_offset), patch("os.pread", partial), self.assertRaises(InvalidDisc):
                self.probe(image)

    def test_wrong_magic_bad_id_and_ambiguous_platform(self):
        for offset, data in ((0, b"ZISO"), (0x8000, b"../"), (0x8018, bytes(4)),
                             (0x801C, bytes.fromhex("c2339f3d"))):
            image = bytearray(ciso())
            image[offset:offset + len(data)] = data
            with self.subTest(offset=offset), self.assertRaises(InvalidDisc):
                self.probe(image)

    def test_large_sparse_file_has_constant_read_budget(self):
        image = bytearray(ciso(region_code=1, block_size=0x80000))
        image[8:8 + 10240] = bytes([1]) * 10240
        size = 0x8000 + 5 * 1024**3
        with patch("os.pread", wraps=os.pread) as read:
            game = self.probe(image, size=size)
        self.assertEqual((game.region, game.region_source), ("USA", "disc"))
        self.assertEqual(sum(call.args[1] for call in read.call_args_list), 0x8000 + 128 + 4)
        self.assertEqual(self.path.stat().st_size, size)
