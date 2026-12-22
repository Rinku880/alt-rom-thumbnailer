"""Shared MIME database smoke checks in a disposable XDG data directory."""

import configparser
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import install
from tests.fixtures import gcz, rvz
from tools.check_mime import detect, probes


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
                entry.read_string(install.descriptor_bytes(root / "app", False).decode())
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
                self.assertIn("application/x-nintendo-disc-container", install.NINTENDO_TYPES)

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
