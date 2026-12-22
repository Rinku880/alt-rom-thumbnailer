"""Synthetic WDF files covering both table placements and sparse logical data."""

import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from alt_rom_thumbnailer import wdf as reader
from alt_rom_thumbnailer.identity import Game, InvalidDisc
from tests.fixtures import iso, pack_wdf, wdf


class WdfTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "disc.bin"

    def probe(self, data):
        self.path.write_bytes(data)
        with self.path.open("rb") as stream:
            return reader.identify(stream.fileno(), stream.read(72), len(data))

    def test_versions_table_placements_and_platforms(self):
        for version, front in ((1, False), (2, False), (2, True)):
            for platform in ("wii", "gamecube"):
                with self.subTest(version=version, front=front, platform=platform):
                    data = wdf("TSTJ01", platform, version=version, front=front, disc_number=1, revision=3)
                    self.assertEqual(self.probe(data), Game(platform, "wdf", "TSTJ01", "Japan", 1, 3))
                    self.assertEqual(self.path.read_bytes(), data)

    def test_sparse_fragments_and_empty_eof_marker(self):
        disc = iso("TSTP01", "gamecube", revision=7)
        chunks = [(0, disc[:3]), (3, disc[3:8]), (28, disc[28:30]), (30, disc[30:32]), (0x8000, b"")]
        for version in (1, 2):
            with self.subTest(version=version):
                game = self.probe(pack_wdf(chunks, version=version))
                self.assertEqual(game, Game("gamecube", "wdf", "TSTP01", "PAL", 0, 7))

    def test_v1_modern_fields_and_nonsequential_storage(self):
        disc = iso("TSTP01")
        # A writer can append a block early in the virtual disc after a later
        # one. The table is sorted by logical position, not physical storage.
        data = bytearray(pack_wdf([(0, disc[24:28]), (24, disc[:8])], version=1))
        struct.pack_into(">III", data, 12, 56, 4, 1)
        first = 56 + 12 + 8
        struct.pack_into(">QQ", data, first + 12, 60, 8)
        struct.pack_into(">QQ", data, first + 28 + 12, 56, 4)
        self.assertEqual(self.probe(data), Game("wii", "wdf", "TSTP01", "PAL", 0, 0))

    def test_header_and_table_validation(self):
        original = wdf()
        for offset, fmt, value in (
            (4, "4s", b"XXXX"), (8, "I", 0), (8, "I", 3), (12, "I", 57),
            (16, "I", 3), (16, "I", 1 << 31), (20, "I", 1), (24, "Q", 127),
            (32, "Q", 0), (32, "Q", 129), (40, "I", 1), (44, "I", 0),
            (44, "I", 0xFFFFFFFF), (48, "Q", 55), (48, "Q", 2**64 - 1),
            (56, "6s", b"../T01"), (56 + 0x18, "I", 0), (56 + 128, "8s", b"BADMAGIC"),
        ):
            data = bytearray(original)
            struct.pack_into(">" + fmt, data, offset, value)
            with self.subTest(offset=offset, value=value), self.assertRaises(InvalidDisc):
                self.probe(data)

    def test_corrupt_chunk_offsets_order_and_missing_disc_data(self):
        original = wdf()
        entry = 56 + 128 + 8
        for field, value in ((0, 0x8000), (8, 55), (8, 57), (8, 2**64 - 1), (16, 0), (16, 129)):
            data = bytearray(original)
            struct.pack_into(">Q", data, entry + field, value)
            with self.subTest(field=field, value=value), self.assertRaises(InvalidDisc):
                self.probe(data)
        front = bytearray(wdf(front=True))
        struct.pack_into(">Q", front, 56 + 8 + 8, 56)
        for data in (
            front, wdf(version=1, front=True),
            pack_wdf([(0, iso()), (127, b"x")]), pack_wdf([(0, iso()), (200, b""), (201, b"x")]),
            pack_wdf([(0, iso()[:8])]), pack_wdf([(24, iso()[24:28])]),
        ):
            with self.subTest(size=len(data)), self.assertRaises(InvalidDisc):
                self.probe(data)

    def test_split_or_truncated_files(self):
        for data in (wdf(version=1), wdf(), wdf(front=True)):
            for length in (0, 55, 72, len(data) - 1):
                with self.subTest(size=len(data), length=length), self.assertRaises(InvalidDisc):
                    self.probe(data[:length])

    def test_short_reads_after_open(self):
        data = wdf()
        for replies in ([data[184:-1]], [data[184:], data[56:183]]):
            with patch("os.pread", side_effect=replies), self.assertRaises(InvalidDisc):
                self.probe(data)

    def test_fragmented_header_and_long_table_have_fixed_read_budget(self):
        chunks = [(i, bytes([value])) for i, value in enumerate(iso("TSTP01"))]
        chunks.extend((i, b"x") for i in range(128, 4096))
        data = pack_wdf(chunks, version=1, image_size=6 * 1024**3)
        with patch("os.pread", wraps=os.pread) as read:
            self.assertEqual(self.probe(data).game_id, "TSTP01")
        self.assertLessEqual(72 + sum(call.args[1] for call in read.call_args_list), 3820)
        self.assertLessEqual(read.call_count, 129)
