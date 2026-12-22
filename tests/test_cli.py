"""High-level tests for a real header, provider, cache and CLI together."""

import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from alt_rom_thumbnailer import __main__, config, network
from tests.fixtures import gcz, iso, rvz, samples, wbfs, wdf


class CliTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, HOME=str(self.home), XDG_CONFIG_HOME="",
                                     XDG_CACHE_HOME="", XDG_DATA_HOME=""))
        self.source = self.home / "Confidential [OTHER1] 01.不明"
        self.output = self.home / "Preview.png"
        self.source.write_bytes(rvz("TSTP01"))
        image = io.BytesIO()
        Image.new("RGB", (192, 256), "navy").save(image, "PNG")
        self.fetch = self.enterContext(patch.object(network, "download", return_value=image.getvalue()))

    def invoke(self, *args, status=0):
        out, err = io.StringIO(), io.StringIO()
        with patch.object(sys, "argv", ["alt-rom-thumbnailer", *map(str, args)]):
            with redirect_stdout(out), redirect_stderr(err):
                self.assertEqual(__main__.main(), status, err.getvalue())
        return out.getvalue()

    def test_isolated_identify_and_invalid_input(self):
        result = json.loads(self.invoke("identify", self.source))
        self.assertEqual(result["region_source"], "id")
        self.assertEqual(result["game_id"], "TSTP01")
        self.source.write_bytes(b"RVZ\x01" + bytes(160))
        self.invoke("thumbnail", self.source, self.output, 128, status=1)
        self.assertFalse(self.output.exists())
        self.assertFalse(config.cache_dir().exists())
        self.fetch.assert_not_called()

    def test_private_paths_never_reach_provider_and_offline_cache_survives_process_exit(self):
        config.config_path().parent.mkdir(parents=True)
        config.config_path().write_text('pal_language = "IT"\nartwork = ["disc","cover"]\n')
        self.invoke("thumbnail", self.source, self.output, 128, "--offline", status=1)
        self.fetch.assert_not_called()
        self.invoke("thumbnail", self.source, self.output, 128)
        self.fetch.assert_called_once()
        self.assertEqual(self.fetch.call_args.args[0], "https://art.gametdb.com/wii/disc/IT/TSTP01.png")
        self.assertEqual(self.source.read_bytes(), rvz("TSTP01"))
        with Image.open(self.output) as image:
            self.assertEqual(image.size, (96, 128))
        target = self.home / "other.png"
        run = [sys.executable, "-m", "alt_rom_thumbnailer", "thumbnail", self.source, target, "64", "--offline"]
        subprocess.run(run, check=True, timeout=10)
        with Image.open(target) as image:
            self.assertEqual(image.size, (48, 64))
        self.invoke("clear-cache")
        self.invoke("thumbnail", self.source, self.home / "absent.png", 64, "--offline", status=1)

    def test_both_consoles_and_containers_render(self):
        for console, title in (("wii", "TSTE01"), ("gamecube", "GCXJ02")):
            for suffix, label, data in samples(title, console):
                with self.subTest(console=console, suffix=suffix):
                    self.source.write_bytes(data)  # Identical misleading filename in every case.
                    meta = json.loads(self.invoke("identify", self.source))
                    self.assertEqual((meta["game_id"], meta["platform"], meta["format"]), (title, console, label))
                    output = self.home / f"{title}-{suffix}.png"
                    # Warm the cache from RVZ. Every other representation must render offline.
                    flags = [] if suffix == "rvz" else ["--offline"]
                    self.invoke("thumbnail", self.source, output, 128, *flags)
                    self.assertEqual(self.source.read_bytes(), data)
                    with Image.open(output) as image:
                        self.assertEqual(image.size, (96, 128))
        self.assertEqual(self.fetch.call_count, 2)

    def test_alternate_block_layouts_and_split_first_file_render(self):
        for console, title in (("wii", "TSTE01"), ("gamecube", "GCXJ02")):
            first = bytearray(wbfs(title, console))
            struct.pack_into(">I", first, 4, 8 * 1024**3 // 512)  # Simulate a larger split set.
            for variant, data in (
                ("split.wbfs", first),
                ("v1.wdf", wdf(title, console, version=1)),
                ("front.wdf", wdf(title, console, front=True)),
                ("stored.gcz", gcz(title, console, stored=True)),
                ("stored.nkit.gcz", gcz(title, console, stored=True, nkit=True)),
            ):
                with self.subTest(console=console, variant=variant):
                    self.source.write_bytes(data)
                    output = self.home / f"{title}-{variant}.png"
                    self.invoke("thumbnail", self.source, output, 128)
                    with Image.open(output) as image:
                        self.assertEqual(image.size, (96, 128))
                    self.assertEqual(self.source.read_bytes(), data)
        self.assertEqual(self.fetch.call_count, 2)

    def test_invalid_containers_never_trigger_online_lookups(self):
        for suffix, _, data in samples("TSTE01", "wii"):
            with self.subTest(suffix=suffix):
                self.source.write_bytes(data[:72])
                self.invoke("thumbnail", self.source, self.output, 128, status=1)
        # A damaged container must never be treated as raw even with a forged inner signature.
        for marker in (b"CISO", b"WBFS"):
            with self.subTest(marker=marker):
                self.source.write_bytes(marker + iso("TSTP01")[4:])
                self.invoke("thumbnail", self.source, self.output, 128, status=1)
        self.fetch.assert_not_called()
        self.assertFalse(self.output.exists())
        self.assertFalse(config.cache_dir().exists())

    def test_excluded_previews_stop_before_artwork_settings_or_network(self):
        for console in ("wii", "gamecube"):
            for suffix, label, data in samples("TSTP01", console):
                self.source.write_bytes(data)
                for name in (console, *label.split(".")):
                    with self.subTest(console=console, suffix=suffix, name=name):
                        with patch.object(config.Settings, "load") as settings:
                            self.invoke("thumbnail", f"--no-{name}", self.source, self.output, 128, status=1)
                            settings.assert_not_called()
        self.assertFalse(self.output.exists())
        self.assertFalse(config.cache_dir().exists())
        self.fetch.assert_not_called()

    def test_nkit_exclusion_preserves_regular_disc_previews(self):
        self.source.write_bytes(iso("TSTP01"))
        self.invoke("thumbnail", "--no-nkit", self.source, self.output, 128)
        self.assertTrue(self.output.is_file())
        self.fetch.assert_called_once()

    def test_invalid_configuration_and_size_fail_before_network(self):
        self.invoke("thumbnail", self.source, self.output, -1, status=1)
        self.invoke("thumbnail", self.source, self.output, 2049, status=1)
        config.config_path().parent.mkdir(parents=True)
        config.config_path().write_text('online = "false"')
        self.invoke("thumbnail", self.source, self.output, 256, status=1)
        self.fetch.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_disguised_rom_cannot_be_its_own_output(self):
        self.output.write_bytes(rvz())
        self.invoke("thumbnail", self.output, self.output, 128, status=1)
        self.assertEqual(self.output.read_bytes(), rvz())
