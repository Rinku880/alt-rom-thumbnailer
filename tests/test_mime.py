"""Shared MIME database smoke checks in a disposable XDG data directory."""

import configparser
from contextlib import redirect_stdout
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import install
from tests.fixtures import gcz, rvz
from tools import check_mime
from tools.check_mime import detect, probes


class MimeDiagnosticTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.user = self.root / "user/thumbnailers"
        self.system = self.root / "system/thumbnailers"
        self.user.mkdir(parents=True)
        self.system.mkdir(parents=True)
        self.entry = self.user / "alt-rom-thumbnailer.thumbnailer"
        self.enterContext(patch.dict(os.environ, XDG_DATA_HOME=str(self.user.parent),
                                     XDG_DATA_DIRS=str(self.system.parent)))

    def invoke(self, *args):
        output = io.StringIO()
        with patch("sys.argv", ["check_mime", *args]), redirect_stdout(output):
            check_mime.main()
        return output.getvalue()

    def test_disabled_formats_are_reported_even_when_shared_mime_matches(self):
        self.entry.write_bytes(install.descriptor_bytes(self.root / "app", excluded=frozenset({"iso", "wbfs"})))
        with patch.object(check_mime, "detect", return_value="application/x-wii-rom"):
            result = self.invoke("--all")
        self.assertEqual(result.count("disabled by --no-iso"), 6)
        self.assertEqual(result.count("disabled by --no-wbfs"), 2)
        self.assertIn("wii.rvz", result)

    def test_missing_generic_registration_has_current_guidance(self):
        self.entry.write_bytes(install.descriptor_bytes(self.root / "app", generic_iso=False))
        output = io.StringIO()
        with (patch("sys.argv", ["check_mime", "--all"]), redirect_stdout(output),
              patch.object(check_mime, "detect", return_value="application/vnd.efi.iso"),
              self.assertRaises(SystemExit)):
            check_mime.main()
        self.assertIn("generic ISO not registered", output.getvalue())
        self.assertNotIn("requires --iso", output.getvalue())

    def test_overlaps_follow_xdg_precedence_and_never_execute_helpers(self):
        self.entry.write_bytes(install.descriptor_bytes(self.root / "app"))
        example = "[Thumbnailer Entry]\nExec=false %i %o %s\nMimeType=application/x-iso9660-image;text/plain;\n"
        (self.system / "overlap.thumbnailer").write_text(example)
        (self.system / "shadowed.thumbnailer").write_text(example)
        (self.user / "shadowed.thumbnailer").write_text(example.replace("application/x-iso9660-image", "image/png"))
        (self.user / "no-exec.thumbnailer").write_text(example.replace("Exec=", "Ignore="))
        (self.system / "broken.thumbnailer").write_text("bad entry")
        with patch("subprocess.Popen", side_effect=AssertionError("unexpected command")):
            result = self.invoke("--conflicts")
        self.assertIn("overlap.thumbnailer", result)
        self.assertIn("application/x-iso9660-image", result)
        self.assertNotIn("shadowed.thumbnailer", result)
        self.assertNotIn("no-exec.thumbnailer", result)
        self.assertNotIn("text/plain", result)
        self.assertIn("Skipped", result)
        self.entry.write_bytes(install.descriptor_bytes(self.root / "app", excluded=frozenset({"iso"})))
        self.assertIn("No other standard entry", self.invoke("--conflicts"))

    def test_inventory_includes_duplicate_basenames_and_specialized_services(self):
        self.entry.write_bytes(install.descriptor_bytes(self.root / "app"))
        example = "[Thumbnailer Entry]\nExec=false %i %o %s\nMimeType=application/x-rvz;\n"
        for directory in (self.user, self.system):
            (directory / "other.thumbnailer").write_text(example)
        xfce = self.system.parent / "xfce4/thumbnailers"
        xfce.mkdir(parents=True)
        (xfce / "special.service").write_text(
            "[Specialized Thumbnailer]\nName=other\nMimeTypes=application/x-rvz;text/plain;\n"
        )
        with patch("subprocess.Popen", side_effect=AssertionError("unexpected command")):
            result = self.invoke("--all-conflicts")
        self.assertEqual(result.count("other.thumbnailer"), 2)
        self.assertIn("special.service", result)
        self.assertNotIn("text/plain", result)

    def test_gio_flag_does_not_invoke_a_kde_mime_finder(self):
        self.entry.write_bytes(install.descriptor_bytes(self.root / "app"))
        with (patch.object(check_mime, "qt_finder", side_effect=AssertionError("Qt selected")),
              patch("subprocess.check_output", return_value="standard::content-type: application/x-rvz")):
            self.assertIn("Using GIO", self.invoke("--gio"))


@unittest.skipUnless(shutil.which("update-mime-database") and shutil.which("gio"), "requires shared-mime-info and gio")
class MimeTests(unittest.TestCase):
    def test_isolated_mime_registration_with_and_without_existing_converter(self):
        for custom, other in [(True, False), (False, True), (True, True)]:
            with self.subTest(custom=custom, other=other), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                data = root / "data"
                packages = data / "mime/packages"
                packages.mkdir(parents=True)
                if custom:
                    shutil.copy(install.PACKAGE.parent / "contrib/alt-rom-thumbnailer-rvz.xml", packages)
                if other:
                    (packages / "second.xml").write_text(
                        '<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">'
                        '<mime-type type="application/x-rvz-image"><glob pattern="*.rvz"/>'
                        '<magic priority="60"><match type="string" value="RVZ\\001" offset="0"/></magic>'
                        '</mime-type></mime-info>'
                    )
                sample = root / "Synthetic disc.rvz"
                sample.write_bytes(rvz())
                with patch.dict(os.environ, HOME=tmp, XDG_DATA_HOME=str(data), XDG_DATA_DIRS=str(root / "empty")):
                    subprocess.run(["update-mime-database", packages.parent], check=True, timeout=10)
                    detected = detect(sample)
                entry = configparser.ConfigParser(interpolation=None)
                entry.read_string(install.descriptor_bytes(root / "app").decode())
                self.assertIn(detected, entry["Thumbnailer Entry"]["MimeType"].split(";"))
                if not other:
                    self.assertEqual(detected, "application/x-rvz")
                if not custom:
                    self.assertEqual(detected, "application/x-rvz-image")

    def test_disc_image_fallback_and_existing_converter_types(self):
        for converter in (True, False):
            with self.subTest(converter=converter), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                packages = root / "data/mime/packages"
                packages.mkdir(parents=True)
                types = ("gcm", "gcz", "wia", "wbfs", "ciso", "wbi")
                if converter:
                    globs = "".join(f'<glob pattern="*.{ext}" weight="20"/>' for ext in types)
                    (packages / "converter.xml").write_text(
                        '<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">'
                        '<mime-type type="application/x-nintendo-disc-container">'
                        f'{globs}</mime-type></mime-info>'
                    )
                else:
                    types += ("rvm", "wdf")
                    shutil.copy(install.PACKAGE.parent / "contrib/alt-rom-thumbnailer-disc-images.xml", packages)
                env = dict(HOME=tmp, XDG_DATA_HOME=str(root / "data"), XDG_DATA_DIRS=str(root / "empty"))
                with patch.dict(os.environ, **env):
                    subprocess.run(["update-mime-database", packages.parent], check=True, timeout=10)
                    for name, image in probes(True):
                        suffix = name.split(".")[-1]
                        if suffix not in types:
                            continue
                        sample = root / name
                        sample.write_bytes(image)
                        with self.subTest(name=name):
                            self.assertEqual(detect(sample), "application/x-nintendo-disc-container")
                    for name in ("Other.iso", "Sidecar.wbf1", "Other.cso"):
                        path = root / name
                        path.write_bytes(bytes(1024))
                        self.assertNotEqual(detect(path), "application/x-nintendo-disc-container")
                self.assertIn("application/x-nintendo-disc-container", install.mime_types(frozenset(), True))

    def test_specific_existing_glob_wins_over_optional_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            packages = root / "data/mime/packages"
            packages.mkdir(parents=True)
            shutil.copy(install.PACKAGE.parent / "contrib/alt-rom-thumbnailer-disc-images.xml", packages)
            (packages / "specific.xml").write_text(
                '<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">'
                '<mime-type type="application/x-gcz-image"><glob pattern="*.gcz" weight="50"/>'
                '</mime-type></mime-info>'
            )
            with patch.dict(os.environ, HOME=tmp, XDG_DATA_HOME=str(root / "data"), XDG_DATA_DIRS=str(root / "empty")):
                subprocess.run(["update-mime-database", packages.parent], check=True, timeout=10)
                path = root / "Existing type.gcz"
                path.write_bytes(gcz())
                self.assertEqual(detect(path), "application/x-gcz-image")
