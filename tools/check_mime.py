"""Run python3 -m tools.check_mime from the checkout after installation.

Compare host MIME detection against the installed descriptor. Uses synthetic
data only. This does not run a thumbnailer or verify KIO plugin priority.
"""

import configparser
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from install import NAME
from tests.fixtures import rvz


def detect(sample: Path) -> str:
    finder = shutil.which("kmimetypefinder6") or shutil.which("kmimetypefinder")
    if finder:
        print(f"Using {finder} (Qt)")
        result = subprocess.run([finder, sample], text=True, capture_output=True, timeout=5)
        if result.returncode == 1 and not result.stderr:
            return "application/octet-stream"
        result.check_returncode()
        return result.stdout.strip()
    print("Qt MIME finder unavailable. GLib may differ from Dolphin.")
    key = "standard::content-type"
    output = subprocess.check_output(["gio", "info", "-a", key, sample], text=True, timeout=5)
    for line in output.splitlines():
        if line.strip().startswith(key + ":"):
            return line.split(key + ":", 1)[1].strip()
    raise ValueError("GIO did not report a content type")


def main() -> None:
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    entry = data / "thumbnailers" / f"{NAME}.thumbnailer"
    with TemporaryDirectory() as tmp:
        sample = Path(tmp) / "Synthetic test.rvz"
        sample.write_bytes(rvz())
        mime = detect(sample)
        print(f"Detected {mime}")
    config = configparser.ConfigParser(interpolation=None)
    with entry.open(encoding="utf-8") as stream:
        config.read_file(stream)
    types = config.get("Thumbnailer Entry", "MimeType").split(";")
    if mime not in types:
        raise SystemExit(f"No exact match in {entry}. Check the host RVZ MIME registration.")
    print(f"Exact match in {entry}. Verify previews separately in Dolphin.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, configparser.Error, subprocess.SubprocessError, ValueError) as error:
        raise SystemExit(str(error)) from error
