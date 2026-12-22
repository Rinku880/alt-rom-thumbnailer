"""Synthetic WBFS directories and first blocks. No game content is required."""

import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from alt_rom_thumbnailer import wbfs as reader
from alt_rom_thumbnailer.identity import Game, InvalidDisc
from tests.fixtures import WBFS_BLOCK, iso, wbfs


class WbfsTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "misleading.bin"

    def probe(self, data):
        self.path.write_bytes(data)
        with self.path.open("rb") as stream:
            return reader.identify(stream.fileno(), stream.read(72), len(data))

    def test_both_consoles_and_physical_region(self):
        for platform in ("wii", "gamecube"):
            with self.subTest(platform=platform):
                data = wbfs("TSTP01", platform, region_code=1, disc_number=1, revision=2)
                self.assertEqual(self.probe(data), Game(platform, "wbfs", "TSTP01", "USA", 1, 2, "disc"))
                self.assertEqual(self.path.read_bytes(), data)

    def test_sparse_slots_and_noncontiguous_mapping_ignore_wbfs_alias(self):
        for hd_shift in (9, 12):
            with self.subTest(hd_shift=hd_shift):
                data = wbfs(slot=101, first=2, hd_shift=hd_shift, alias="ALTJ01")
                self.assertEqual(self.probe(data), Game("wii", "wbfs", "TSTP01", "PAL", 0, 0))

    def test_split_first_part_is_sufficient_and_does_not_open_a_sibling(self):
        self.path = self.path.with_suffix(".wbfs")
        data = bytearray(wbfs())
        struct.pack_into(">I", data, 4, 8 * 1024**3 // 512)
        self.path.write_bytes(data)
        with (
            self.path.open("rb") as stream,
            patch("os.open", side_effect=AssertionError("unexpected file open")),
            patch("io.open", side_effect=AssertionError("unexpected file open")),
            patch("builtins.open", side_effect=AssertionError("unexpected file open")),
        ):
            game = reader.identify(stream.fileno(), stream.read(72), len(data))
        self.assertEqual(game.game_id, "TSTP01")
        with self.assertRaises(InvalidDisc):
            self.probe(data[:WBFS_BLOCK])  # Metadata alone cannot validate a WBFS alias.

    def test_empty_multidisc_invalid_and_out_of_bounds_slots(self):
        original = wbfs()
        for index, value in [(0, 0), (0, 2), (0, 5), (1, 1), (499, 1)]:
            data = bytearray(original)
            data[12 + index] = value
            with self.subTest(index=index, value=value), self.assertRaises(InvalidDisc):
                self.probe(data)
        data = bytearray(original)
        data[12] = 0
        data[12 + 499] = 1
        with self.assertRaises(InvalidDisc):
            self.probe(data)

    def test_malformed_geometry_and_mappings(self):
        original = wbfs()
        for pos, fmt, value in (
            (0, "4s", b"XXXX"), (4, "I", 0), (4, "I", 4096), (4, "I", 0xFFFFFFFF),
            (8, "B", 8), (8, "B", 13), (9, "B", 20), (9, "B", 255),
            (0x300, "H", 0), (0x300, "H", 2), (0x300, "H", 65535),
            (0x218, "I", 0), (WBFS_BLOCK + 0x18, "I", 0), (WBFS_BLOCK, "6s", b"../T01"),
        ):
            data = bytearray(original)
            struct.pack_into(">" + fmt, data, pos, value)
            with self.subTest(pos=pos, value=value), self.assertRaises(InvalidDisc):
                self.probe(data)
        for length in (0, 11, 72, 512, WBFS_BLOCK + 32, len(original) - 1):
            with self.subTest(length=length), self.assertRaises(InvalidDisc):
                self.probe(original[:length])

    def test_smaller_blocks_with_region_inside_first_block(self):
        for shift in (19, 20):
            image = bytearray(wbfs()[:2 << shift])
            struct.pack_into(">I", image, 4, len(image) >> 9)
            image[9] = shift
            disc = iso("TSTP01", region_code=1)
            image[1 << shift:(1 << shift) + len(disc)] = disc
            with self.subTest(shift=shift):
                self.assertEqual(self.probe(image).region, "USA")

    def test_conflicting_signatures(self):
        data = bytearray(wbfs())
        data[0x200:0x280] = iso(platform="gamecube")
        with self.assertRaises(InvalidDisc):
            self.probe(data)

    def test_sparse_large_file_and_bounded_reads(self):
        # A 6 GiB image with 4 KiB HD sectors and 64 MiB WBFS blocks.
        size = 6 * 1024**3
        data = bytearray(0x2000)
        struct.pack_into(">4sIBB", data, 0, b"WBFS", size >> 12, 12, 26)
        data[12] = 1
        data[0x1000:0x1080] = iso()
        struct.pack_into(">H", data, 0x1100, 90)
        with self.path.open("wb") as stream:
            stream.write(data)
            stream.seek(90 << 26)
            stream.write(iso(region_code=2))
            stream.truncate(size)
        with self.path.open("rb") as stream, patch("os.pread", wraps=os.pread) as read:
            game = reader.identify(stream.fileno(), stream.read(72), size)
        self.assertEqual((game.game_id, game.region), ("TEST01", "PAL"))
        self.assertLessEqual(72 + sum(call.args[1] for call in read.call_args_list), 4486)
        self.assertEqual(self.path.stat().st_size, size)
