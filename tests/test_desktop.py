"""Exercise native command contracts in a private home, without a desktop session."""

import configparser
from contextlib import redirect_stderr, redirect_stdout
import io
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
        legacy = f'[Thumbnailer Entry]\nExec="{self.launcher}" thumbnail %i %o %s\n'
        self.entry.write_bytes(install.managed(legacy.encode()))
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

    def fake_factory(self):
        # Exercise the staged archive, private MIME, XDG artwork and output guard.
        # This models a successful library call without importing a desktop stack.
        script = self.home / "factory.py"
        script.write_text(
            "import configparser, os, shlex, subprocess, sys\n"
            "from pathlib import Path\n"
            "root = Path(os.environ['XDG_DATA_HOME'])\n"
            "config = configparser.ConfigParser(interpolation=None)\n"
            "config.read(root / 'thumbnailers/alt-rom-thumbnailer.thumbnailer')\n"
            "entry = config['Thumbnailer Entry']\n"
            "assert entry['MimeType'] == sys.argv[3] + ';'\n"
            "assert sys.argv[3].startswith('application/x-alt-rom-thumbnailer-probe-')\n"
            "assert '--offline' in entry['Exec']\n"
            "output = root / '.gnome_desktop_thumbnail.qr9X18'\n"
            "output.touch(mode=0o600)\n"
            "args = {'%i': sys.argv[2], '%s': '96', '%o': str(output)}\n"
            "subprocess.run([args.get(a, a) for a in shlex.split(entry['Exec'])], check=True)\n"
            "assert output.read_bytes().startswith(bytes.fromhex('89504e470d0a1a0a'))\n"
        )
        self.enterContext(patch.object(install, "FACTORY_PROBE", script))

    def test_nemo_native_probe_and_both_temporary_names(self):
        self.manager("nemo")
        self.fake_factory()
        selected = desktop.select([], [])
        self.assertEqual(selected, {"nemo"})
        with redirect_stdout(io.StringIO()):
            self.assertEqual(install.configure(targets=selected, offline=True), selected)
        self.assertIn("--desktop nemo", self.command())
        self.assertEqual(list(self.launcher.parent.iterdir()), [self.launcher])
        for prefix in ("gnome", "cinnamon"):
            output = self.home / f".{prefix}_desktop_thumbnail.A7t1yu"
            output.touch(mode=0o600)
            self.preview(self.split_first(output), output)
        self.manager("dolphin")
        self.install("--no-nemo", "--offline")
        self.assertNotIn("--desktop nemo", self.command())
        self.assertIn("Unexpected temporary output", self.preview(self.split_first(output), output, success=False))

    def test_blocked_factory_preserves_previous_install_or_skips_only_that_target(self):
        self.manager("nemo")
        self.install("--file-manager", "dolphin")
        original = self.launcher.read_bytes(), self.entry.read_bytes()
        with (patch.object(install, "probe_factory", return_value="sandbox blocked launch"),
              redirect_stderr(io.StringIO()) as errors):
            with self.assertRaisesRegex(ValueError, "left unchanged"):
                install.configure(targets=desktop.select([], []))
            self.assertIn("Skipping Nemo", errors.getvalue())
            self.assertEqual(original, (self.launcher.read_bytes(), self.entry.read_bytes()))
            self.manager("thunar")
            self.assertEqual(install.configure(targets=desktop.select([], [])), {"thunar"})
        self.assertNotIn("--desktop nemo", self.command())
        self.assertIn("--desktop thunar", self.command())

    def test_factory_probe_missing_or_timed_out(self):
        program = install.launcher_bytes()
        for result, message in ((subprocess.CompletedProcess([], 2), "unavailable"),
                                (subprocess.CompletedProcess([], 1), "cause is unknown"),
                                (subprocess.TimeoutExpired([], 15), "timed out")):
            with patch.object(subprocess, "run", side_effect=[result]):
                self.assertIn(message, install.probe_factory("nemo", self.launcher, program))
            self.assertEqual(list(self.launcher.parent.iterdir()), [])

    def test_sandbox_launch_failures_identify_the_staged_command_without_logging_paths(self):
        script = self.home / "factory.py"
        script.write_text(
            "import os, sys\n"
            "from pathlib import Path\n"
            "domain, stream = (('CinnamonDesktop', sys.stdout) if sys.argv[1] == 'nemo' "
            "else ('GnomeDesktop', sys.stderr))\n"
            "assert domain in os.environ['G_MESSAGES_DEBUG'].split()\n"
            "app = Path(sys.argv[2]).parent / 'alt-rom-thumbnailer'\n"
            "assert app.is_file()\n"
            "print(f'{domain}-DEBUG: bwrap: execvp {app}: No such file or directory', file=stream)\n"
            "sys.exit(1)\n"
        )
        self.enterContext(patch.object(install, "FACTORY_PROBE", script))
        for manager in ("nemo", "nautilus"):
            with self.subTest(manager=manager), redirect_stderr(io.StringIO()) as errors:
                with self.assertRaisesRegex(ValueError, "left unchanged"):
                    install.configure(targets=frozenset({manager}))
                message = errors.getvalue()
                self.assertIn("Bubblewrap could not start the user-local thumbnailer", message)
                self.assertNotIn(str(self.home), message)
                self.assertNotIn("-DEBUG", message)
                self.assertFalse(self.entry.exists())
                self.assertEqual(list(self.launcher.parent.iterdir()), [])

    def test_bubblewrap_invocation_or_unrelated_error_is_not_a_diagnosis(self):
        program = install.launcher_bytes()

        def unrelated_failure(args, **kwargs):
            app = kwargs["cwd"] / install.NAME
            command = f"Spawning thumbnailer: bwrap --unshare-all {app} thumbnail --offline"
            return subprocess.CompletedProcess(args, 1, command.encode(), b"bwrap: execvp /other: not found")

        with patch.object(subprocess, "run", side_effect=unrelated_failure):
            self.assertIn("cause is unknown", install.probe_factory("nemo", self.launcher, program))

    def test_cinnamon_native_factory_call(self):
        from tools import probe_factory

        with patch.object(probe_factory.ctypes, "CDLL") as load:
            api = load.return_value
            api.gnome_desktop_thumbnail_factory_new.return_value = 123
            self.assertTrue(probe_factory.generate("nemo", self.source, "application/x-rvz"))
            load.assert_called_once_with("libcinnamon-desktop.so.4")
            api.gnome_desktop_thumbnail_factory_generate_thumbnail.assert_called_once_with(
                123, self.source.as_uri().encode(), b"application/x-rvz",
            )

    def test_nautilus_probed_output_and_exclusion(self):
        self.manager("nautilus")
        self.fake_factory()
        selected = desktop.select([], [])
        self.assertEqual(selected, {"nautilus"})
        with redirect_stdout(io.StringIO()):
            self.assertEqual(install.configure(targets=selected, offline=True), selected)
        self.assertIn("--desktop nautilus", self.command())
        output = self.home / ".gnome_desktop_thumbnail.Dg4TU8"
        output.touch(mode=0o600)
        self.preview(self.split_first(output), output)
        self.manager("thunar")
        self.install("--no-nautilus", "--offline")
        self.assertNotIn("--desktop nautilus", self.command())
        self.assertIn("Unexpected temporary output", self.preview(self.split_first(output), output, success=False))

    def test_gnome_factory_abi_and_failure(self):
        from tools import probe_factory

        with patch.object(probe_factory.ctypes, "CDLL") as load:
            api = load.return_value
            api.gnome_desktop_thumbnail_factory_new.return_value = 456
            generate = api.gnome_desktop_thumbnail_factory_generate_thumbnail
            generate.return_value = None
            self.assertFalse(probe_factory.generate("nautilus", self.source, "application/x-rvz"))
            load.assert_called_once_with("libgnome-desktop-4.so.2")
            generate.assert_called_once_with(456, self.source.as_uri().encode(), b"application/x-rvz", None, None)
            self.assertEqual(len(generate.argtypes), 5)

    def test_all_managers_together_and_independent_factory_failure(self):
        for command in ("dolphin", "nautilus", "nemo", "cosmic-files", "thunar"):
            self.manager(command)
        self.assertEqual(desktop.detect(), set(desktop.MANAGERS))
        self.fake_factory()
        with redirect_stdout(io.StringIO()):
            selected = install.configure(targets=desktop.select([], []), offline=True)
        self.assertEqual(selected, set(desktop.MANAGERS))
        self.assertEqual(self.command().count("--desktop"), 5)
        self.assertEqual(list(self.entry.parent.iterdir()), [self.entry])
        with (patch.object(install, "probe_factory", side_effect=["blocked", None]),
              redirect_stderr(io.StringIO()) as errors, redirect_stdout(io.StringIO())):
            selected = install.configure(targets=desktop.select([], []), offline=True)
        self.assertIn("Skipping Nautilus", errors.getvalue())
        self.assertEqual(selected, set(desktop.MANAGERS) - {"nautilus"})
        self.assertNotIn("--desktop nautilus", self.command())
        self.assertIn("--desktop nemo", self.command())

    def test_changing_only_one_home_cannot_replace_or_remove_an_installation(self):
        self.manager("dolphin")
        self.install()
        original = self.launcher.read_bytes(), self.entry.read_bytes()
        for key in ("XDG_DATA_HOME", "HOME"):
            with patch.dict(os.environ, {key: str(self.home / "other")}):
                self.install(status=1)
                self.install("--uninstall", status=1)
            self.assertEqual(original, (self.launcher.read_bytes(), self.entry.read_bytes()))
        self.entry.unlink()
        self.install()
        self.assertEqual(self.entry.read_bytes(), original[1])

    def test_isolated_box_leaves_host_intact(self):
        self.manager("dolphin")
        self.install()
        host = self.launcher.read_bytes(), self.entry.read_bytes()
        box = self.home / "temporary box"
        with patch.dict(os.environ, HOME=str(box), XDG_DATA_HOME=str(box / "data")):
            self.install("--file-manager", "cosmic", "--offline")
            self.assertTrue((box / ".local/bin/alt-rom-thumbnailer").exists())
            self.install("--uninstall")
        self.assertEqual(host, (self.launcher.read_bytes(), self.entry.read_bytes()))

    def test_exclude_tumbler_even_if_the_plugin_ignores_disabled(self):
        self.manager("cosmic-files")
        self.manager("dolphin")
        self.manager("thunar")
        self.install("--no-thunar", "--no-cosmic-files", "--offline")
        self.assertNotIn("--desktop cosmic", self.command())
        output = self.home / "tumbler-3abX42.png"
        output.touch(mode=0o600)
        self.assertIn("Tumbler previews are disabled", self.preview(self.split_first(output), output, success=False))
