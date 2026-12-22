"""Compare the desktop's MIME choices with the installed descriptor.

Only synthetic inputs are used. This does not run KIO or access the network.
"""

import argparse
import configparser
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory

from install import ISO_TYPES, NAME
from tests.fixtures import rvz, samples


def qt_finder() -> str | None:
    return shutil.which("kmimetypefinder6") or shutil.which("kmimetypefinder")


def detect(sample: Path) -> str:
    finder = qt_finder()
    if finder:
        result = subprocess.run([finder, sample], text=True, capture_output=True, timeout=5)
        if result.returncode == 1 and not result.stderr:
            return "application/octet-stream"
        result.check_returncode()
        return result.stdout.strip()
    key = "standard::content-type"
    output = subprocess.check_output(["gio", "info", "-a", key, sample], text=True, timeout=5)
    for line in output.splitlines():
        if line.strip().startswith(key + ":"):
            return line.split(key + ":", 1)[1].strip()
    raise ValueError("GIO did not report a content type")


def probes(all_formats: bool):
    if not all_formats:
        yield "Synthetic test.rvz", rvz()
        return
    for platform in ("wii", "gamecube"):
        for suffix, _, data in samples("TSTP01", platform):
            yield f"{platform}.{suffix}", data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--all", action="store_true", help="probe all disc formats instead of RVZ alone")
    args = parser.parse_args()
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    entry = data / "thumbnailers" / f"{NAME}.thumbnailer"
    config = configparser.ConfigParser(interpolation=None)
    with entry.open(encoding="utf-8") as stream:
        config.read_file(stream)
    types = set(config.get("Thumbnailer Entry", "MimeType").split(";")) - {""}
    finder = qt_finder()
    print(f"Using {finder} (Qt)" if finder else "Qt MIME finder unavailable. GLib may differ from Dolphin.")
    matched = True
    with TemporaryDirectory() as tmp:
        for name, image in probes(args.all):
            sample = Path(tmp) / name
            sample.write_bytes(image)
            mime = detect(sample)
            status = "match"
            if mime not in types:
                matched = False
                status = "requires --iso" if mime in ISO_TYPES else "no exact match"
            print(f"{name:<22} {mime:<40} {status}")
    if not matched:
        raise SystemExit(f"Some types are absent from {entry}. See docs/dolphin.md for options.")
    print(f"Exact matches in {entry}. Verify previews separately in Dolphin.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, configparser.Error, subprocess.SubprocessError, ValueError) as error:
        raise SystemExit(str(error)) from error
