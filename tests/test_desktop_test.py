"""Run the Distrobox preparation and a private bus without a graphical session."""

from contextlib import redirect_stderr
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from tools import desktop_test


class DesktopTestMessages(unittest.TestCase):
    def test_failed_setup_does_not_dump_the_subprocess_command(self):
        failure = subprocess.CalledProcessError(1, ["python3", "/private/path/install.py"])
        with (patch.object(sys, "argv", ["desktop_test", "nautilus", "--prepare-only"]),
              patch.object(desktop_test, "prepare", side_effect=failure),
              redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit) as stopped):
            desktop_test.main()
        self.assertEqual(stopped.exception.code, 1)
        self.assertEqual(errors.getvalue(), "Desktop test stopped before opening Nautilus.\n")


@unittest.skipUnless(all(shutil.which(name) for name in ("update-mime-database", "gio")),
                     "requires GIO and shared-mime-info")
class DesktopHarnessTests(unittest.TestCase):
    def test_private_home_and_mime_routes(self):
        self.check_environment("--prepare-only")

    @unittest.skipUnless(shutil.which("dbus-run-session"), "requires dbus-run-session")
    def test_session_handoff(self):
        bus = subprocess.run(["dbus-run-session", "--", "true"], timeout=10, text=True, capture_output=True)
        if bus.returncode:
            self.skipTest(f"Private session bus unavailable ({bus.stderr.strip()})")
        self.check_environment()

    def check_environment(self, *args):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        host_app = home / ".local/bin/alt-rom-thumbnailer"
        host_app.parent.mkdir(parents=True)
        host_app.write_bytes(b"host command")
        host_data = home / "host share"
        host_data.mkdir()
        # A stand-in confirms the environment delivered to the launched GUI.
        fake = home / "thunar"
        fake.write_text(
            f"#!{sys.executable} -I\n"
            "import os, sys\n"
            "from pathlib import Path\n"
            "assert os.environ['DBUS_SESSION_BUS_ADDRESS'] not in ('', 'host')\n"
            "assert Path(sys.argv[1]) == Path.home() / 'Discs'\n"
            "assert Path(os.environ['XDG_DATA_HOME']) == Path.home() / '.local/share'\n"
            "assert os.environ['GSETTINGS_BACKEND'] == 'keyfile'\n"
            "(Path.home() / 'started').touch()\n"
        )
        fake.chmod(0o700)
        env = dict(os.environ, HOME=str(home), XDG_DATA_HOME=str(host_data), DBUS_SESSION_BUS_ADDRESS="host",
                   PATH=str(home) + os.pathsep + os.environ["PATH"])
        result = subprocess.run([sys.executable, "-m", "tools.desktop_test", "thunar", *args], env=env,
                                cwd=desktop_test.ROOT, timeout=60, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        box, = home.glob("alt-rom-test-*")
        self.assertEqual((box / "started").exists(), "--prepare-only" not in args)
        self.assertEqual(host_app.read_bytes(), b"host command")
        self.assertEqual(list(host_data.iterdir()), [])
        self.assertEqual(len(list((box / "Discs").iterdir())), 22)
        env = desktop_test.environment(box)
        app = box / ".local/bin/alt-rom-thumbnailer"
        entry = box / ".local/share/thumbnailers/alt-rom-thumbnailer.thumbnailer"
        self.assertIn("--offline", entry.read_text())
        for label, color in (("Wii", (0, 0, 255)), ("GC", (255, 0, 0))):
            source = box / f"Discs/{label} [TSTP01].rvz"
            mime = subprocess.check_output(["gio", "info", "-a", "standard::content-type", source],
                                           env=env, text=True, timeout=10)
            selected = mime.split("standard::content-type: ")[-1].strip()
            self.assertIn(selected, entry.read_text().split("MimeType=")[1].split(";"))
            output = box / f"{label}.png"
            subprocess.run([app, "thumbnail", "--offline", source, output, "128"], env=env,
                           check=True, timeout=15)
            with Image.open(output) as image:
                self.assertEqual(image.convert("RGB").getpixel((0, 0)), color)
