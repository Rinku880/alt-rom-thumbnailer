import fcntl
import io
import os
import struct
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

from PIL import Image, PngImagePlugin

from alt_rom_thumbnailer.images import MAX_BYTES, InvalidImage, decode, read_local, write_png


def encoded(image, **options):
    buffer = io.BytesIO()
    image.save(buffer, "PNG", **options)
    return buffer.getvalue()


def chunk(kind, payload):
    return (
        struct.pack(">I", len(payload))
        + kind
        + payload
        + struct.pack(">I", zlib.crc32(kind + payload))
    )


class ImageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.output = self.root / "KIO temp.png"
        self.image = Image.new("RGBA", (60, 30), (10, 20, 30, 128))
        self.png = encoded(self.image)

    def test_strips_metadata_before_inflation_and_returns_independent_pixels(self):
        metadata = PngImagePlugin.PngInfo()
        metadata.add_text("author", "user notes")
        metadata.add_text("note", "X" * 2_000_000, zip=True)
        data = encoded(self.image, pnginfo=metadata)
        with patch.object(PngImagePlugin.PngStream, "chunk_zTXt") as inflater:
            image = decode(data)
            inflater.assert_not_called()
        self.assertEqual(image.info, {})
        self.assertEqual(image.mode, "RGBA")
        self.assertEqual(image.getpixel((0, 0)), (10, 20, 30, 128))

    def test_palette_transparency_survives(self):
        image = Image.new("P", (1, 1))
        image.putpalette([10, 20, 30])
        result = decode(encoded(image, transparency=0))
        self.assertEqual(result.getpixel((0, 0)), (10, 20, 30, 0))
        self.assertEqual(result.info, {})

    def test_rejects_bad_chunks_and_non_png(self):
        for data in (
            b"GIF89a",
            b"\xff\xd8\xff",
            self.png[:-1],
            self.png + b"extra",
            self.png[:33] + chunk(b"ABCD", b"") + self.png[33:],
            self.png[:33] + chunk(b"IDAT", b"bad deflate") + self.png[-12:],
            self.png[:33] + chunk(b"tEXt", b"") * 4096 + self.png[33:],
        ):
            with self.subTest(length=len(data)), self.assertRaises(InvalidImage):
                decode(data)

    def test_checks_header_pixels_and_end_checksums(self):
        for index in (29, 42, -1):
            data = bytearray(self.png)
            data[index] ^= 1
            with self.subTest(index=index), self.assertRaises(InvalidImage):
                decode(bytes(data))

    def test_rejects_resource_limits_and_animations_before_decoding(self):
        def huge_header(w, h):
            return chunk(b"IHDR", struct.pack(">II", w, h) + self.png[24:29])

        cases = [
            self.png + bytes(MAX_BYTES),
            self.png[:8] + huge_header(4097, 1) + self.png[33:],
            self.png[:8] + huge_header(2001, 2000) + self.png[33:],
            self.png[:33] + chunk(b"tEXt", bytes(256 * 1024 + 1)) + self.png[33:],
            self.png[:33] + chunk(b"acTL", struct.pack(">II", 2, 0)) + self.png[33:],
            self.png[:33] + chunk(b"fcTL", bytes(26)) + self.png[33:],
        ]
        with patch.object(Image, "open") as opener:
            for data in cases:
                with self.subTest(length=len(data)), self.assertRaises(InvalidImage):
                    decode(data)
            opener.assert_not_called()

    def test_local_file_only(self):
        source = self.root / "source.png"
        source.write_bytes(self.png)
        self.assertEqual(read_local(source).size, (60, 30))
        link = self.root / "link.png"
        link.symlink_to(source)
        fifo = self.root / "pipe.png"
        os.mkfifo(fifo)
        for special in (link, fifo, self.root):
            with self.subTest(special=special), self.assertRaises((InvalidImage, OSError)):
                read_local(special)
        with source.open("wb") as stream:
            stream.truncate(MAX_BYTES + 1)
        with self.assertRaises(InvalidImage):
            read_local(source)

    def test_thumbnail_keeps_aspect_ratio_and_strips_source_info(self):
        self.image.info["icc_profile"] = b"private"
        write_png(self.image, self.output, 20)
        self.assertEqual(self.image.size, (60, 30))
        self.assertEqual(self.output.stat().st_mode & 0o077, 0)
        with Image.open(self.output) as result:
            result.load()
            self.assertEqual(result.size, (20, 10))
            self.assertEqual(result.info, {})
            self.assertEqual(result.mode, "RGBA")

    def test_kio_empty_file_can_be_filled_without_upscaling(self):
        self.output.touch()
        inode = self.output.stat().st_ino
        write_png(self.image, self.output, 2048)
        self.assertEqual(self.output.stat().st_ino, inode)
        self.assertEqual(read_local(self.output).size, self.image.size)

    def test_refuses_invalid_size_and_extension(self):
        for size in (0, 2049, 5.5, True, "32"):
            with self.subTest(size=size), self.assertRaises(ValueError):
                write_png(self.image, self.output, size)
        with self.assertRaises(ValueError):
            write_png(self.image, self.output.with_suffix(".rvz"), 32)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_refuses_nonempty_linked_or_special_outputs(self):
        target = self.root / "existing.png"
        target.write_bytes(self.png)
        empty = self.root / "empty.png"
        empty.touch()
        self.output.symlink_to(empty)
        hard = self.root / "hard.png"
        hard.touch()
        os.link(hard, self.root / "other.png")
        fifo = self.root / "special.png"
        os.mkfifo(fifo)
        for path in (target, self.output, hard, fifo):
            with self.subTest(path=path), self.assertRaises((ValueError, OSError)):
                write_png(self.image, path, 32)
        self.assertEqual(empty.read_bytes(), b"")
        self.assertEqual(hard.read_bytes(), b"")
        self.assertEqual(target.read_bytes(), self.png)

    def test_refuses_other_owners_and_concurrent_writers(self):
        self.output.touch()
        with patch("os.getuid", return_value=os.getuid() + 1), self.assertRaises(ValueError):
            write_png(self.image, self.output, 64)
        with self.output.open("ab") as owner:
            fcntl.flock(owner, fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                write_png(self.image, self.output, 64)
        self.assertEqual(self.output.read_bytes(), b"")

    def test_refuses_swapped_output(self):
        self.output.touch()
        replacement = self.root / "replacement.png"
        replacement.touch()
        real_open = os.open

        def swap(path, flags, *args):
            if not flags & os.O_CREAT:
                replacement.replace(path)
            return real_open(path, flags, *args)

        with patch("os.open", side_effect=swap), self.assertRaises(ValueError):
            write_png(self.image, self.output, 32)
        self.assertEqual(self.output.read_bytes(), b"")
