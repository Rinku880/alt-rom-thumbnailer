import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from alt_rom_thumbnailer.formats import InvalidDisc, identify
from alt_rom_thumbnailer.identity import Game
from tests.fixtures import gcz, iso, nkit_iso, rvz, update_checksums, wia


class DiscTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "misleading [FAKE99].txt"

    def probe(self, data):
        self.path.write_bytes(data)
        return identify(self.path)

    def test_both_consoles_and_formats_without_filename_hints(self):
        for platform in ("wii", "gamecube"):
            for fixture in (rvz, wia, iso):
                with self.subTest(platform=platform, fixture=fixture.__name__):
                    image = fixture("TSTP01", platform, disc_number=1, revision=2)
                    self.assertEqual(
                        self.probe(image),
                        Game(platform, fixture.__name__, "TSTP01", "PAL", 1, 2, "id"),
                    )
                    self.assertEqual(self.path.read_bytes(), image)

    def test_raw_disc_aliases_and_nkit_require_the_inner_signature(self):
        for platform, extension in (("wii", ".rvm"), ("gamecube", ".gcm")):
            with self.subTest(platform=platform):
                self.path = self.path.with_suffix(extension)
                self.assertEqual(self.probe(iso("TSTP01", platform)).format, "iso")
                nkit = nkit_iso("TSTP01", platform)
                self.assertEqual(self.probe(nkit), Game(platform, "nkit.iso", "TSTP01", "PAL", 0, 0))
                self.assertEqual(self.probe(nkit[:-1]).format, "iso")
                self.assertEqual(self.probe(nkit[:-1] + b"2").format, "iso")
                with self.assertRaises(InvalidDisc):
                    self.probe(bytes(128) + nkit[128:])

    def test_disc_region_takes_precedence_over_inferred_market(self):
        for platform in ("wii", "gamecube"):
            game = self.probe(iso("TSTE01", platform, region_code=2))
            self.assertEqual((game.region, game.region_source), ("PAL", "disc"))
            game = self.probe(iso("TSTE01", platform, region_code=0xFFFFFFFF))
            self.assertEqual((game.region, game.region_source), ("USA", "id"))

    def test_id6_case_and_market_exceptions(self):
        cases = [
            ("TSTJ5d", "wii", 0, "Japan"),
            ("TSTK01", "wii", 0, "Korea"),
            ("TSTE01", "gamecube", 0x30, "Korea"),
            ("TSTE01", "gamecube", 0x2F, "USA"),
            ("TSTA01", "gamecube", 0, "World"),
            ("TSTW01", "wii", 0, "Unknown"),
            ("TSTX01", "gamecube", 0, "Unknown"),
        ]
        for game_id, platform, revision, region in cases:
            with self.subTest(game_id=game_id, revision=revision):
                game = self.probe(rvz(game_id, platform, revision=revision))
                self.assertEqual((game.game_id, game.region), (game_id, region))

    def test_rejects_non_ascii_and_unsafe_ids(self):
        for bad_id in (b"\x00STP01", b"TSTP..", b"AA/AA1", b"\xe9STP01", b"TSTP0\n"):
            for image, offset in ((iso(), 0), (rvz(), 0x58)):
                data = bytearray(image)
                data[offset:offset + 6] = bad_id
                if offset:
                    update_checksums(data)
                with self.subTest(bad_id=bad_id, offset=offset), self.assertRaises(InvalidDisc):
                    self.probe(data)

    def test_tiny_compressed_gcz_can_be_shorter_than_wia_header(self):
        self.assertEqual(self.probe(gcz(block_size=128)).format, "gcz")

    def test_generic_iso_filesystem_has_no_nintendo_identity(self):
        self.path = self.path.with_suffix(".iso")
        with self.assertRaises(InvalidDisc):
            self.probe(bytes(32768) + b"\x01CD001\x01" + bytes(2041))

    def test_extensions_do_not_establish_a_format(self):
        self.path = self.path.with_suffix(".rvz")
        for image in (b"", bytes(0x500), b"WIA\x01" + rvz()[4:], rvz()[:-1], iso()[:-1]):
            with self.subTest(length=len(image)), self.assertRaises(InvalidDisc):
                self.probe(image)
        self.assertEqual(self.probe(iso("RVZE01")).format, "iso")

    def test_bad_or_ambiguous_signature(self):
        for sig in (bytes(8), bytes.fromhex("5D1C9EA3 C2339F3D")):
            image = bytearray(iso())
            image[0x18:0x20] = sig
            with self.assertRaises(InvalidDisc):
                self.probe(image)

    def test_both_wia_and_rvz_checksums_are_enforced(self):
        for fixture in (rvz, wia):
            for offset in (0x34, 0x58):
                image = bytearray(fixture())
                image[offset] ^= 1
                with self.subTest(fixture=fixture.__name__, offset=offset), self.assertRaises(InvalidDisc):
                    self.probe(image)

    def test_wia_compression_modes_and_compatible_versions(self):
        for method in range(5):
            image = bytearray(wia())
            struct.pack_into(">II", image, 4, 0x00090000, 0x00080000)
            struct.pack_into(">III", image, 0x4C, method, 0, 0x600000)
            update_checksums(image)
            with self.subTest(method=method):
                self.assertEqual(self.probe(image).format, "wia")

    def test_wia_rejects_bad_fields_even_with_valid_checksums(self):
        for offset, value in [
            (4, 0x00070000), (8, 0x01000001), (0x48, 1),
            (0x4C, 5), (0x54, 0), (0x54, 0x20000), (0x54, 0x200001),
        ]:
            image = bytearray(wia())
            struct.pack_into(">I", image, offset, value)
            if offset == 4:
                struct.pack_into(">I", image, 8, value)
            update_checksums(image)
            with self.subTest(offset=offset, value=value), self.assertRaises(InvalidDisc):
                self.probe(image)

    def test_invalid_rvz_fields_even_with_valid_checksums(self):
        for offset, kind, value in [
            (4, "I", 0x00020000),  # Old format
            (8, "I", 0x01000001),  # Requires a newer reader
            (0x0C, "I", 0xD4),  # Missing compressor data size
            (0x0C, "I", 0xFFFFFFFF),  # Oversized length
            (0x24, "Q", 127),  # No room for a disc prefix
            (0x2C, "Q", len(rvz()) + 1),  # Truncated file
            (0x48, "I", 1),  # GameCube container, Wii disc
            (0x48, "I", 3),  # Unknown disc type value
            (0x4C, "I", 1),  # WIA PURGE
            (0x54, "I", 0),  # Zero-length chunk
            (0x54, "I", 0x8001),  # Unaligned chunk
            (0x70, "I", 0),  # Missing Wii magic
            (0x11C, "B", 8),  # Oversized compressor metadata
        ]:
            data = bytearray(rvz())
            struct.pack_into(">" + kind, data, offset, value)
            update_checksums(data)
            with self.subTest(offset=offset, value=value), self.assertRaises(InvalidDisc):
                self.probe(data)

    def test_variable_rvz_header_length_and_unknown_type_hint(self):
        for length in (0xD5, 0xDC, 0x100):
            image = bytearray(rvz(header_length=length))
            struct.pack_into(">I", image, 0x48, 0)
            update_checksums(image)
            self.assertEqual(self.probe(image).platform, "wii")
        with self.assertRaises(InvalidDisc):
            self.probe(rvz(header_length=4097))

    def test_bounded_reads_of_large_sparse_files(self):
        size = 5 * 1024**3
        for fixture, budget in ((rvz, 292), (wia, 292), (iso, 140), (nkit_iso, 140)):
            data = bytearray(fixture())
            if fixture in (rvz, wia):
                struct.pack_into(">Q", data, 0x2C, size)
                update_checksums(data)
            with self.path.open("wb") as stream:
                stream.write(data)
                stream.truncate(size)
            with patch("os.pread", wraps=os.pread) as read:
                identify(self.path)
            self.assertEqual(sum(call.args[1] for call in read.call_args_list), budget)
            self.assertEqual(self.path.stat().st_size, size)

    def test_unsupported_file_types_and_missing_input(self):
        with self.assertRaises(FileNotFoundError):
            identify(self.path)
        os.mkfifo(self.path)
        for path in (self.path, self.path.parent):
            with self.assertRaises(InvalidDisc):
                identify(path)
