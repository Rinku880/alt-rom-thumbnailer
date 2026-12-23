"""Exercise native command contracts in a private home, without a desktop session."""

import configparser
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

import install
from alt_rom_thumbnailer import desktop
from tests.fixtures import rvz


class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())) / "Test home"
        self.data = self.home / "xdg data"
        self.bin = self.home / "bin"
        self.bin.mkdir(parents=True)
        self.enterContext(patch.dict(
            os.environ, HOME=str(self.home), PATH=str(self.bin), XDG_DATA_HOME=str(self.data),
            XDG_CONFIG_HOME=str(self.home / "config"), XDG_CACHE_HOME=str(self.home / "cache"),
        ))
        self.launcher = self.home / ".local/bin/alt-rom-thumbnailer"
        self.entry = self.data / "thumbnailers/alt-rom-thumbnailer.thumbnailer"
        self.source = self.home / "It's a [disc] %i $(test).rvz"
        self.source.write_bytes(rvz("TSTP01"))
        self.art = self.data / "alt-rom-thumbnailer/artwork/wii/TSTP01.png"
        self.art.parent.mkdir(parents=True)
        Image.new("RGB", (192, 256), "blue").save(self.art)

    def manager(self, name):
        (self.bin / name).touch(mode=0o700)

    def install(self, *args, status=0):
        result = subprocess.run([sys.executable, install.__file__, *args], cwd=self.home, timeout=30,
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, status, result.stderr)
        return result.stdout + result.stderr

    def entry_data(self):
        config = configparser.ConfigParser(interpolation=None)
        config.read(self.entry)
        return config

    def command(self):
        section = self.entry_data()["Thumbnailer Entry"]
        self.assertIn("application/x-rvz", section["MimeType"].split(";"))
        return section["Exec"]

    def preview(self, command, output, *, success=True):
        result = subprocess.run(command, cwd=self.home, timeout=15, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0 if success else 1, result.stderr)
        self.assertEqual(self.source.read_bytes(), rvz("TSTP01"))
        if success:
            with Image.open(output) as image:
                self.assertEqual((image.format, image.size), ("PNG", (72, 96)))
                self.assertEqual(image.convert("RGB").getpixel((0, 0)), (0, 0, 255))
        return result.stderr

    def test_detect_executable_only_and_explicit_targets(self):
        (self.bin / "dolphin").touch(mode=0o600)
        self.assertFalse(desktop.detect())
        self.manager("Thunar")
        self.manager("dolphin6")
        self.assertEqual(desktop.detect(), {"thunar", "dolphin"})
        self.assertEqual(desktop.select([], ["dolphin"]), {"thunar"})
        self.assertEqual(desktop.select(["dolphin"], []), {"dolphin"})
        self.assertEqual(desktop.select(["dolphin", "thunar"], []), {"dolphin", "thunar"})

    def test_empty_selection_and_bad_flags_preserve_existing_install(self):
        self.install("--file-manager", "dolphin")
        original = self.launcher.read_bytes(), self.entry.read_bytes()
        self.assertIn("No file manager selected", self.install(status=1))
        self.manager("dolphin")
        self.install("--no-dolphin", status=1)
        self.install("--file-manager", "thunar", "--no-thunar", status=1)
        self.install("--uninstall", "--no-dolphin", status=2)
        self.assertEqual(original, (self.launcher.read_bytes(), self.entry.read_bytes()))

    def test_upgrade_v02_to_shared_registration_and_uninstall(self):
        # v0.2 used the same two paths and the v1 ownership marker.
        self.launcher.parent.mkdir(parents=True)
        self.launcher.write_bytes(install.managed(b"#!/bin/false\nold launcher"))
        self.entry.parent.mkdir(parents=True)
        self.entry.write_bytes(install.managed(b"[Thumbnailer Entry]\nExec=old thumbnail %i %o %s\n"))
        other = self.entry.with_name("another.thumbnailer")
        other.write_bytes(b"untouched")
        self.manager("dolphin")
        self.manager("thunar")
        self.install("--no-wbfs", "--no-gamecube", "--offline")
        command = self.command()
        self.assertEqual(command.count("--desktop"), 2)
        for flag in ("--desktop dolphin", "--desktop thunar", "--no-wbfs", "--no-gamecube", "--offline"):
            self.assertIn(flag, command)
        self.assertNotIn("application/x-wbfs;", self.entry.read_text())
        self.assertNotIn("Disabled=true", self.entry.read_text())
        self.install("--no-thunar")
        self.assertTrue(self.entry_data().getboolean("X-Tumbler Settings", "Disabled"))
        self.assertNotIn("--desktop thunar", self.command())
        self.assertEqual(set(self.entry.parent.iterdir()), {self.entry, other})
        for path in self.bin.iterdir():
            path.unlink()
        self.install("--uninstall")
        self.assertFalse(self.entry.exists())
        self.assertFalse(self.launcher.exists())
        self.assertEqual(other.read_bytes(), b"untouched")
        self.assertTrue(self.art.exists())

    def test_tumbler_expands_quoted_paths_before_splitting(self):
        self.manager("thunar")
        self.manager("dolphin")
        self.install("--no-dolphin", "--offline")
        command = self.command()
        self.assertNotIn("--desktop dolphin", command)
        output = self.home / "tumbler-3abX42.png"
        output.touch(mode=0o600)
        expanded = command.replace("%o", shlex.quote(str(output))).replace("%s", "96")
        self.preview(shlex.split(expanded.replace("%i", shlex.quote(str(self.source)))), output)
        with self.assertRaises(ValueError):
            desktop.validate_output(self.home / "abcd12.png", ["thunar"])

    def split_first(self, output):
        # COSMIC constructs argv with literal argv[0], replacing only standalone fields.
        codes = {"%i": str(self.source), "%o": str(output), "%s": "96"}
        return [codes.get(arg, arg) for arg in shlex.split(self.command())]

    def test_cosmic_tempfile_and_multiple_managers(self):
        self.manager("cosmic-files")
        self.install("--offline")
        self.assertIn("--desktop cosmic", self.command())
        output = self.home / "cosmic-files-Abc123"
        output.touch(mode=0o600)
        inode = output.stat().st_ino
        self.preview(self.split_first(output), output)
        self.assertEqual(output.stat().st_ino, inode)
        self.manager("dolphin")
        self.manager("thunar")
        self.install("--offline")
        self.assertEqual(self.command().count("--desktop"), 3)
        output.unlink()
        output.touch(mode=0o600)
        self.preview(self.split_first(output), output)
        self.install("--offline", "--no-cosmic")
        self.assertNotIn("--desktop cosmic", self.command())
        output.unlink()
        output.touch(mode=0o600)
        self.assertIn("Unexpected temporary output", self.preview(self.split_first(output), output, success=False))
        self.assertEqual(output.read_bytes(), b"")

    def test_cosmic_output_must_be_an_existing_safe_tempfile(self):
        self.manager("cosmic-files")
        self.install("--offline")
        output = self.home / "cosmic-files-Abc123"
        self.preview(self.split_first(output), output, success=False)
        self.assertFalse(output.exists())
        for unsafe in ("preview", "cosmic-files-rvz123.iso", "arbitrary.png"):
            path = self.home / unsafe
            path.touch()
            self.preview(self.split_first(path), path, success=False)
            self.assertEqual(path.read_bytes(), b"")
        output.symlink_to(self.source)
        self.preview(self.split_first(output), output, success=False)
        output.unlink()
        output.write_bytes(b"existing")
        self.preview(self.split_first(output), output, success=False)
        self.assertEqual(output.read_bytes(), b"existing")
        output.unlink()
        output.touch(mode=0o600)
        self.preview([self.launcher, "thumbnail", "--offline", self.source, output, "96"], output, success=False)
        self.assertEqual(output.read_bytes(), b"")

    def test_cosmic_literal_launcher_path(self):
        path = self.home / "100% local"
        self.assertEqual(desktop.executable(path, frozenset({"cosmic"})), str(path))
        with self.assertRaisesRegex(ValueError, "without %"):
            install.descriptor_bytes(path, targets=frozenset({"cosmic", "thunar"}))
