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
from tests.fixtures import rvz
from tools.check_mime import detect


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
