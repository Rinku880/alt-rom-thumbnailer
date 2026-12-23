"""Exercise user-local installs without touching the invoking user's home."""

import configparser
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipapp
import zipfile

from PIL import Image

import install
from alt_rom_thumbnailer import __version__
from tests.fixtures import rvz, samples


class InstallerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        # Keep legacy Dolphin cases independent of the test machine.
        self.bin = self.base / "bin"
        self.bin.mkdir()
        (self.bin / "dolphin").touch(mode=0o700)
        self.home = self.base / "Alex 100%"
        self.data = self.base / "XDG share"
        self.launcher = self.home / ".local/bin/alt-rom-thumbnailer"
        self.entry = self.data / "thumbnailers/alt-rom-thumbnailer.thumbnailer"
        self.enterContext(patch.dict(
            os.environ,
            PATH=str(self.bin),
            HOME=str(self.home),
            XDG_DATA_HOME=str(self.data),
            XDG_CONFIG_HOME=str(self.home / ".config"),
            XDG_CACHE_HOME=str(self.home / ".cache"),
        ))

        # A tiny probe package lets us verify exactly what reaches the command line.
        self.source = self.base / "alt_rom_thumbnailer"
        self.source.mkdir()
        (self.source / "__init__.py").write_text("")
        (self.source / "__main__.py").write_text(
            "import json, sys\nprint(json.dumps([sys.flags.isolated, *sys.argv[1:]]))\n"
        )
        (self.source / "private.txt").write_text("do not package")
        self.enterContext(patch.object(install, "PACKAGE", self.source))

    def descriptor(self, path=None):
        config = configparser.ConfigParser(interpolation=None)
        config.read(path or self.entry)
        return config["Thumbnailer Entry"]

    @staticmethod
    def expand(command, source, output, size):
        # Model the KIO 6.32+ split-then-expand contract. Never execute a shell.
        codes = {"%i": str(source), "%o": str(output), "%s": str(size)}
        return [codes.get(arg, arg.replace("%%", "%")) for arg in shlex.split(command)]

    def test_isolated_zipapp_and_descriptor_arguments(self):
        install.configure()
        self.assertEqual(zipapp.get_interpreter(self.launcher), f"{sys.executable} -I")
        self.assertEqual(self.launcher.stat().st_mode & 0o777, 0o700)
        with zipfile.ZipFile(self.launcher) as archive:
            self.assertCountEqual(
                archive.namelist(),
                ["LICENSE", "__main__.py", "alt_rom_thumbnailer/__init__.py", "alt_rom_thumbnailer/__main__.py"],
            )
            self.assertEqual(archive.read("LICENSE"), install.LICENSE.read_bytes())
        entry = self.descriptor()
        self.assertTrue(entry["MimeType"].startswith("application/x-rvz;application/x-rvz-image;"))
        types = entry["MimeType"].rstrip(";").split(";")
        self.assertEqual(len(types), len(set(types)))
        for mime in ("x-nintendo-disc-container", "x-wii-rom", "x-gamecube-rom",
                     "x-gcz-image", "x-wia", "x-wbfs", "x-ciso", "x-wbi", "x-wdf"):
            self.assertIn(f"application/{mime}", types)
        self.assertEqual(entry["Exec"], f'"{str(self.launcher).replace("%", "%%")}" thumbnail --desktop dolphin %i %o %s')

        args = ['/games/It\'s "a game" $(echo test).rvz', "/tmp/preview file.png", "256"]
        command = self.expand(entry["Exec"], *args)
        result = subprocess.run(command, cwd=self.base, capture_output=True, check=True, timeout=10)
        self.assertEqual(json.loads(result.stdout), [1, "thumbnail", "--desktop", "dolphin", *args])

    def run_installer(self, *args, status=0):
        result = subprocess.run([sys.executable, install.__file__, *args], cwd=self.base,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, status, result.stderr)
        return result

    def test_iso_default_legacy_flag_opt_out_and_reset(self):
        self.run_installer()
        defaults = self.entry.read_bytes()
        types = self.descriptor()["MimeType"].split(";")
        for mime in ("x-rvz", "x-rvz-image", "x-wii-rom", "x-gamecube-rom", "vnd.efi.iso",
                     "x-cd-image", "x-iso9660-image", "x-compressed-iso"):
            self.assertIn(f"application/{mime}", types)
        self.assertNotIn("application/octet-stream", types)
        self.run_installer("--iso")
        self.assertEqual(self.entry.read_bytes(), defaults)
        self.run_installer("--no-iso")
        entry = self.descriptor()
        self.assertTrue(set(install.ISO_TYPES).isdisjoint(entry["MimeType"].split(";")))
        self.assertNotIn("application/x-gcm;", entry["MimeType"])
        self.assertIn("application/x-wii-rom;", entry["MimeType"])
        self.assertIn("--no-iso", entry["Exec"])
        self.run_installer("--no-generic-iso")
        entry = self.descriptor()
        self.assertEqual(set(types) - set(entry["MimeType"].split(";")), set(install.ISO_TYPES))
        self.assertNotIn("--no-iso", entry["Exec"])
        self.run_installer()
        self.assertEqual(self.entry.read_bytes(), defaults)

    def test_dedicated_mime_exclusions_and_rvz_only(self):
        for name, group in install.FORMAT_TYPES.items():
            with self.subTest(name=name):
                mime = install.mime_types(frozenset({name}), True)
                self.assertTrue(set(group).isdisjoint(mime))
                self.assertIn("application/x-nintendo-disc-container", mime)
                self.assertIn("application/vnd.efi.iso", mime)
                self.assertEqual("application/x-compressed-iso" in mime, name != "ciso")
        self.run_installer("--no-iso", "--no-gcz", "--no-wia", "--no-wbfs", "--no-ciso", "--no-wdf")
        self.assertEqual(self.descriptor()["MimeType"], "application/x-rvz;application/x-rvz-image;")

    def test_shared_types_survive_console_exclusions(self):
        for excluded in ("wii", "gamecube"):
            with self.subTest(excluded=excluded):
                mime = install.mime_types(frozenset({excluded}), False)
                self.assertIn("application/x-wii-rom", mime)
                self.assertIn("application/x-gamecube-rom", mime)
                self.assertNotIn(f"application/x-{excluded}-iso-image", mime)

    def test_conflicting_or_empty_selections_leave_install_untouched(self):
        install.configure()
        before = (self.launcher.read_bytes(), self.entry.read_bytes())
        for options, status in (
            (("--no-wii", "--no-gamecube"), 1),
            (("--no-iso", "--no-rvz", "--no-gcz", "--no-wia", "--no-wbfs", "--no-ciso", "--no-wdf"), 1),
            (("--uninstall", "--no-rvz"), 2),
            (("--iso", "--no-iso"), 2),
            (("--iso", "--no-generic-iso"), 2),
            (("--no-unknown",), 2),
        ):
            with self.subTest(options=options):
                self.run_installer(*options, status=status)
                self.assertEqual((self.launcher.read_bytes(), self.entry.read_bytes()), before)

    def test_installed_exclusions_use_headers_even_with_shared_routes(self):
        self.run_installer("--no-iso", "--no-wii", "--no-ciso", "--no-nkit", "--no-online")
        command = self.descriptor()["Exec"]
        self.assertIn("--offline", command)
        for console in ("wii", "gamecube"):
            art = self.data / "alt-rom-thumbnailer/artwork" / console / "TSTP01.png"
            art.parent.mkdir(parents=True)
            Image.new("RGB", (192, 256), "red").save(art)
            for suffix, label, data in samples("TSTP01", console):
                with self.subTest(console=console, suffix=suffix):
                    source = self.base / "Always misleading.rvz"
                    source.write_bytes(data)
                    output = self.base / f"{console}-{suffix}.png"
                    output.touch(mode=0o600)
                    preview = self.expand(command, source, output, 96)
                    result = subprocess.run(preview, cwd=self.base, capture_output=True, text=True, timeout=15)
                    if console == "wii" or label in ("iso", "ciso", "nkit.iso", "nkit.gcz"):
                        self.assertEqual(result.returncode, 1)
                        self.assertIn("Preview disabled by --no-", result.stderr)
                        self.assertEqual(output.stat().st_size, 0)
                    else:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        with Image.open(output) as image:
                            self.assertEqual(image.size, (72, 96))
                    self.assertEqual(source.read_bytes(), data)

    def test_real_installer_default_xdg_and_clean_uninstall(self):
        os.environ.pop("XDG_DATA_HOME")
        data = self.home / ".local/share"
        xml = data / "mime/packages/custom-rvz.xml"
        xml.parent.mkdir(parents=True)
        xml.write_text("preexisting conversion tool")
        entry = data / "thumbnailers/alt-rom-thumbnailer.thumbnailer"
        command = [sys.executable, install.__file__]
        subprocess.run(command, cwd=self.base, capture_output=True, check=True, timeout=30)
        self.assertTrue(entry.is_file())
        version = subprocess.run(
            [self.launcher, "--version"], cwd=self.base, capture_output=True, text=True, check=True, timeout=15
        )
        self.assertEqual(version.stdout.strip(), f"alt-rom-thumbnailer {__version__}")
        game = self.base / "My game.rvz"
        game.write_bytes(rvz("TEST01"))
        result = subprocess.run(
            [self.launcher, "identify", game], cwd=self.base, capture_output=True, check=True, timeout=15
        )
        self.assertEqual(json.loads(result.stdout)["game_id"], "TEST01")

        config = self.home / ".config/alt-rom-thumbnailer/config.toml"
        config.parent.mkdir(parents=True)
        config.write_text("online = false\n")
        artwork = data / "alt-rom-thumbnailer/artwork/wii/TEST01.png"
        artwork.parent.mkdir(parents=True)
        Image.new("RGB", (192, 96), "red").save(artwork)
        output = self.base / "My preview.png"
        output.touch(mode=0o600)  # KIO opens an empty PNG before launching the command.
        preview = self.expand(self.descriptor(entry)["Exec"], game, output, 96)
        subprocess.run(preview, cwd=self.base, capture_output=True, check=True, timeout=15)
        with Image.open(output) as image:
            self.assertEqual(image.format, "PNG")
            self.assertEqual(image.size, (96, 48))
            self.assertEqual(image.convert("RGB").getpixel((0, 0)), (255, 0, 0))
        self.assertEqual(game.read_bytes(), rvz("TEST01"))

        for _ in range(2):
            subprocess.run(command + ["--uninstall"], cwd=self.base, capture_output=True, check=True, timeout=15)
        self.assertFalse(self.launcher.exists())
        self.assertFalse(entry.exists())
        self.assertEqual(xml.read_text(), "preexisting conversion tool")
        self.assertTrue(artwork.is_file())
        self.assertTrue(config.is_file())

    def test_installed_preview_for_each_disc_layout_offline(self):
        subprocess.run([sys.executable, install.__file__], cwd=self.base, capture_output=True,
                       check=True, timeout=30)
        command = self.descriptor()["Exec"]
        config = self.home / ".config/alt-rom-thumbnailer/config.toml"
        config.parent.mkdir(parents=True)
        config.write_text("online = false\n")
        for console, color in (("wii", (200, 0, 0)), ("gamecube", (0, 0, 200))):
            art = self.data / "alt-rom-thumbnailer/artwork" / console / "TSTP01.png"
            art.parent.mkdir(parents=True)
            Image.new("RGB", (192, 256), color).save(art)
            for suffix, _, data in samples("TSTP01", console):
                with self.subTest(console=console, suffix=suffix):
                    game = self.base / f"Test {console}.{suffix}"
                    game.write_bytes(data)
                    output = self.base / f"{console}-{suffix}.png"
                    output.touch(mode=0o600)
                    preview = self.expand(command, game, output, 128)
                    subprocess.run(preview, cwd=self.base, capture_output=True, check=True, timeout=15)
                    self.assertEqual(game.read_bytes(), data)
                    with Image.open(output) as image:
                        self.assertEqual(image.size, (96, 128))
                        self.assertEqual(image.convert("RGB").getpixel((0, 0)), color)

    def test_unrelated_or_edited_files_are_preserved(self):
        self.launcher.parent.mkdir(parents=True)
        self.launcher.write_bytes(b"not ours")
        for uninstall in (False, True):
            with self.assertRaises(ValueError):
                install.configure(uninstall=uninstall)
        self.assertEqual(self.launcher.read_bytes(), b"not ours")
        self.launcher.unlink()
        install.configure()
        original = self.launcher.read_bytes()
        edited = self.entry.read_bytes() + b"# custom\n"
        self.entry.write_bytes(edited)
        for uninstall in (False, True):
            with self.assertRaises(ValueError):
                install.configure(uninstall=uninstall)
        self.assertEqual(self.launcher.read_bytes(), original)
        self.assertEqual(self.entry.read_bytes(), edited)

    def test_symlinks_and_hardlinks_are_rejected(self):
        self.entry.parent.mkdir(parents=True)
        other = self.base / "other"
        self.entry.symlink_to(other)
        with self.assertRaises(ValueError):
            install.configure()
        self.assertTrue(self.entry.is_symlink())
        self.assertFalse(other.exists())
        self.assertFalse(self.launcher.exists())
        self.entry.unlink()
        install.configure()
        other.hardlink_to(self.launcher)
        with self.assertRaises(ValueError):
            install.configure(uninstall=True)
        self.assertTrue(self.entry.exists())
        self.assertTrue(self.launcher.samefile(other))

    def test_failed_install_and_failed_update_roll_back(self):
        self.entry.parent.mkdir(parents=True)

        def fail_entry(operation):
            def write(src, dst):
                if dst == self.entry:
                    raise PermissionError("descriptor write denied")
                operation(src, dst)

            return write

        with patch.object(os, "link", fail_entry(os.link)), self.assertRaises(PermissionError):
            install.configure()
        self.assertEqual(list(self.launcher.parent.iterdir()), [])
        self.assertEqual(list(self.entry.parent.iterdir()), [])
        install.configure()
        before = (self.launcher.read_bytes(), self.entry.read_bytes())
        (self.source / "new.py").write_text("")
        with patch.object(os, "replace", fail_entry(os.replace)), self.assertRaises(PermissionError):
            install.configure(generic_iso=False)
        self.assertEqual((self.launcher.read_bytes(), self.entry.read_bytes()), before)

    def test_failed_uninstall_restores_entry(self):
        install.configure()
        before = self.entry.read_bytes()
        unlink = Path.unlink

        def prevent_removal(path, **kwargs):
            if path == self.launcher:
                raise PermissionError("launcher removal denied")
            unlink(path, **kwargs)

        with patch.object(Path, "unlink", prevent_removal), self.assertRaises(PermissionError):
            install.configure(uninstall=True)
        self.assertEqual(self.entry.read_bytes(), before)
        self.assertTrue(self.launcher.is_file())

    def test_dependency_failure_does_not_change_installation(self):
        install.configure()
        before = self.launcher.read_bytes()
        with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 1)):
            with self.assertRaisesRegex(ValueError, "Pillow"):
                install.configure(generic_iso=False)
            self.assertEqual(self.launcher.read_bytes(), before)
            install.configure(uninstall=True)  # Must work even without Pillow.

    def test_invalid_paths_fail_before_writing(self):
        with patch.dict(os.environ, XDG_DATA_HOME="relative"), self.assertRaises(ValueError):
            install.configure()
        with patch.object(sys, "executable", "/bad path/python"), self.assertRaises(ValueError):
            install.configure()
        for unsafe in ('/a"b', "/a\nb", "/a\\b"):
            with self.assertRaises(ValueError):
                install.descriptor_bytes(Path(unsafe))
        self.assertFalse(self.launcher.exists())
        self.assertFalse(self.entry.exists())
