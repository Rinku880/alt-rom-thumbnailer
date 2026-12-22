import io
import os
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from alt_rom_thumbnailer import artwork, cache, config, gametdb, network
from alt_rom_thumbnailer.config import Settings
from alt_rom_thumbnailer.identity import Game


def png(color="red"):
    buffer = io.BytesIO()
    Image.new("RGB", (32, 48), color).save(buffer, "PNG")
    return buffer.getvalue()


class ArtworkTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.enterContext(patch.dict(os.environ, HOME=tmp.name, XDG_DATA_HOME=str(home / "data"),
                                     XDG_CACHE_HOME=str(home / "cache"), XDG_CONFIG_HOME=str(home / "config")))
        self.game = Game("wii", "rvz", "TSTP01", "PAL", 0, 0)
        self.settings = Settings()
        self.download = self.enterContext(patch.object(network, "download", return_value=png()))
        self.cover = "https://art.gametdb.com/wii/cover/EN/TSTP01.png"
        self.disc = self.cover.replace("/cover/", "/disc/")

    def calls(self):
        return [call.args[0] for call in self.download.call_args_list]

    def test_strict_settings(self):
        self.assertEqual(Settings.load(), self.settings)
        path = config.config_path()
        path.parent.mkdir(parents=True)
        path.write_text('online = false\npal_language = "IT"\nartwork = ["disc","title"]\ncache_mib = 5')
        self.assertEqual(Settings.load(), Settings(False, ("disc", "title"), "IT", 5))
        for bad in ["unknown = 3", "online = 0", "online = 'no'", 'pal_language = "../"',
                    'artwork = "cover"', "artwork = []", 'artwork = ["cover","cover"]',
                    'artwork = ["bad"]', "cache_mib = true", "cache_mib = 0", "cache_mib = 1025",
                    "online == false", "#" * 16385]:
            with self.subTest(bad=bad[:40]), self.assertRaises(ValueError):
                path.write_text(bad)
                Settings.load()

    def test_locale_preference_and_second_disc_order(self):
        game = replace(self.game, platform="gamecube", disc_number=1)
        settings = Settings(artwork=("disc", "cover3d", "icon", "title"), pal_language="IT")
        urls = list(gametdb.candidates(game, settings))
        self.assertEqual(urls, [
            f"https://art.gametdb.com/wii/{folder}/{language}/TSTP01.png"
            for folder in ("disc2", "disc", "cover3D") for language in ("IT", "EN")
        ])
        for region, code in [("USA", "US"), ("Japan", "JA"), ("Korea", "KO"), ("Unknown", "EN")]:
            candidate = next(gametdb.candidates(replace(game, region=region), self.settings))
            self.assertEqual(candidate, self.cover.replace("/EN/", f"/{code}/"))

    def test_no_online_guesses_for_ambiguous_ids_or_local_types(self):
        for game_id in ("DTLX01", "GNHE5d", "RELS01", "RABAXY"):
            game = replace(self.game, platform="gamecube", game_id=game_id)
            self.assertIsNone(artwork.resolve(game, self.settings))
        self.assertIsNone(artwork.resolve(self.game, Settings(artwork=("title", "icon"))))
        self.download.assert_not_called()

    def test_local_precedence_and_bad_local_fallback(self):
        root = config.artwork_dir() / "wii"
        root.mkdir(parents=True)
        (root / "TSTP01.png").write_bytes(png("blue"))
        (root / "TSTP01.title.png").write_bytes(png("green"))
        settings = Settings(artwork=("cover", "title"))
        self.assertEqual(artwork.resolve(self.game, settings).getpixel((0, 0)), (0, 0, 255, 255))
        (root / "TSTP01.png").write_bytes(b"corrupt")
        self.assertEqual(artwork.resolve(self.game, settings).getpixel((0, 0)), (0, 128, 0, 255))
        self.download.assert_not_called()
        self.assertFalse(config.cache_dir().exists())
        self.assertEqual(artwork.resolve(self.game, self.settings).getpixel((0, 0)), (255, 0, 0, 255))

    def test_validated_cache_reused_across_containers_and_offline(self):
        offline = Settings(online=False)
        self.assertIsNone(artwork.resolve(self.game, offline))
        self.download.assert_not_called()
        self.assertEqual(artwork.resolve(self.game, self.settings).size, (32, 48))
        self.assertEqual(artwork.resolve(replace(self.game, format="iso"), offline).size, (32, 48))
        self.assertIsNotNone(artwork.resolve(self.game, self.settings))
        self.assertEqual(self.calls(), [self.cover])
        other = config.cache_dir() / "keep"
        other.write_bytes(b"unrelated")
        cache.clear(config.cache_dir())
        self.assertIsNone(artwork.resolve(self.game, offline))
        self.assertEqual(other.read_bytes(), b"unrelated")

    def test_404_expires_and_falls_back_while_transient_errors_do_not_poison_cache(self):
        self.download.side_effect = [None, png(), network.TemporaryFailure(), png("blue")]
        now = time.time()
        with patch("time.time", return_value=now):
            self.assertIsNotNone(artwork.resolve(self.game, self.settings))
            self.assertIsNotNone(artwork.resolve(self.game, self.settings))
            self.assertEqual(self.calls(), [self.cover, self.disc])
        with patch("time.time", return_value=now + cache.MISS_TTL + 1):
            # A failed request for the preferred image still permits the cached fallback.
            self.assertEqual(artwork.resolve(self.game, self.settings).getpixel((0, 0)), (255, 0, 0, 255))
            self.assertEqual(artwork.resolve(self.game, self.settings).getpixel((0, 0)), (0, 0, 255, 255))
        self.assertEqual(self.calls(), [self.cover, self.disc, self.cover, self.cover])

    def test_rejects_bad_download_and_recovers_corrupt_cache(self):
        self.download.side_effect = [b"<html>not an image</html>", png()]
        with cache.open_cache(config.cache_dir(), 4096) as store:
            store.store(self.cover, b"damaged")
        self.assertIsNone(artwork.resolve(self.game, self.settings))
        self.assertIsNone(artwork.resolve(self.game, Settings(online=False)))
        self.assertIsNotNone(artwork.resolve(self.game, self.settings))
        self.assertEqual(self.calls(), [self.cover, self.cover])

    def test_service_cooldown_shared_without_negative_caching(self):
        self.download.side_effect = [network.TemporaryFailure(60), png()]
        other = replace(self.game, game_id="ABCP01")
        with patch("time.time", return_value=100):
            self.assertIsNone(artwork.resolve(self.game, self.settings))
            self.assertIsNone(artwork.resolve(other, self.settings))
            with cache.open_cache(config.cache_dir(), 4096) as store:
                self.assertIsNone(store.lookup(self.cover))
        with patch("time.time", return_value=161):
            self.assertIsNotNone(artwork.resolve(self.game, self.settings))
        self.assertEqual(self.calls(), [self.cover, self.cover])

    def test_hard_request_cap(self):
        self.download.return_value = None
        settings = Settings(artwork=("cover", "disc", "cover3d"), pal_language="IT")
        self.assertIsNone(artwork.resolve(self.game, settings))
        self.assertEqual(len(self.calls()), artwork.MAX_REQUESTS)

    def test_bounded_storage_and_recency(self):
        with cache.open_cache(config.cache_dir(), 8) as store:
            with patch("time.time", return_value=100):
                store.store("a", b"1234")
                store.store("b", b"1234")
            with patch("time.time", return_value=200):
                self.assertEqual(store.lookup("a"), b"1234")
                store.store("c", b"5678")
            self.assertIsNone(store.lookup("b"))
            self.assertEqual(store.lookup("a"), b"1234")
            store.store("big", bytes(9))
            self.assertIsNone(store.lookup("big"))
            with patch.object(cache, "MAX_ENTRIES", 3):
                for i in range(10):
                    store.store(str(i), None)
            self.assertEqual(store.db.execute("SELECT COUNT(*) FROM art").fetchone()[0], 3)

    def test_cache_refuses_symlinked_db(self):
        root = config.cache_dir()
        root.mkdir(parents=True)
        target = root / "precious.rvz"
        target.write_bytes(b"unchanged")
        (root / cache.DATABASE).symlink_to(target)
        with self.assertRaises(ValueError):
            artwork.resolve(self.game, self.settings)
        self.assertEqual(target.read_bytes(), b"unchanged")
        self.download.assert_not_called()

    def test_concurrent_requests_share_one_download_and_limit_transfers(self):
        lock = threading.Lock()
        active = high = 0

        def slow_download(url, deadline):
            nonlocal active, high
            with lock:
                active += 1
                high = max(high, active)
            time.sleep(0.08)
            with lock:
                active -= 1
            return png()

        self.download.side_effect = slow_download
        with ThreadPoolExecutor(6) as pool:
            games = [self.game] * 6
            self.assertTrue(all(pool.map(lambda g: artwork.resolve(g, self.settings), games)))
            self.assertEqual(self.calls(), [self.cover])
            games = [replace(self.game, game_id=f"ABCP0{i}") for i in range(6)]
            self.assertTrue(all(pool.map(lambda g: artwork.resolve(g, self.settings), games)))
            self.assertEqual(self.download.call_count, 7)
        self.assertLessEqual(high, cache.SLOTS)
