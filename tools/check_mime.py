"""Compare the desktop's MIME choices with the installed descriptor.

Only synthetic inputs are used. This does not run KIO or access the network.
"""

import argparse
import configparser
import os
from pathlib import Path
import shlex
import shutil
import subprocess
from tempfile import TemporaryDirectory

from alt_rom_thumbnailer import previews
from alt_rom_thumbnailer.formats import identify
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


def read_entry(path: Path) -> configparser.SectionProxy:
    config = configparser.ConfigParser(interpolation=None)
    with path.open(encoding="utf-8") as stream:
        config.read_file(stream)
    if "Thumbnailer Entry" not in config:
        raise ValueError(f"No thumbnailer entry in {path}")
    return config["Thumbnailer Entry"]


def mime_types(section: configparser.SectionProxy) -> set[str]:
    return set(section.get("MimeType", "").split(";")) - {""}


def show_conflicts(entry: Path, types: set[str]) -> None:
    """Find exact MIME overlaps in standard descriptors, without executing them."""
    roots = (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(os.pathsep)
    directories = [entry.parent] + [Path(root) / "thumbnailers" for root in roots if os.path.isabs(root)]
    seen = {entry.name}
    print("Possible overlaps in standard thumbnailers. Native KDE plugins and enabled state are separate.")
    found = False
    for directory in directories:
        for path in sorted(directory.glob("*.thumbnailer")):
            if path.name in seen or not path.is_file():
                continue
            seen.add(path.name)  # Earlier XDG directories shadow the same basename.
            try:
                other = read_entry(path)
            except (OSError, configparser.Error, ValueError) as error:
                print(f"Skipped {path} ({error})")
                continue
            overlap = types & mime_types(other)
            if overlap and other.get("Exec"):
                found = True
                print(path)
                print("  " + ", ".join(sorted(overlap)))
    if not found:
        print("No other standard entry with an exact MIME match found.")
    print("Check native plugins in Configure Dolphin → Interface → Previews. See docs/dolphin.md.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--all", action="store_true", help="probe all disc formats instead of RVZ alone")
    mode.add_argument("--conflicts", action="store_true", help="list standard entries sharing exact MIME types")
    args = parser.parse_args()
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    entry = data / "thumbnailers" / f"{NAME}.thumbnailer"
    section = read_entry(entry)
    types = mime_types(section)
    if args.conflicts:
        show_conflicts(entry, types)
        return
    flags = shlex.split(section.get("Exec", ""))
    excluded = {name for name in previews.EXCLUSIONS if f"--no-{name}" in flags}
    finder = qt_finder()
    print(f"Using {finder} (Qt)" if finder else "Qt MIME finder unavailable. GLib may differ from Dolphin.")
    matched = True
    with TemporaryDirectory() as tmp:
        for name, image in probes(args.all):
            sample = Path(tmp) / name
            sample.write_bytes(image)
            mime = detect(sample)
            game = identify(sample)
            disabled = previews.disabled_by(game.platform, game.format, excluded)
            if disabled:
                status = f"disabled by {disabled}"
            elif mime in types:
                status = "match"
            else:
                matched = False
                status = "generic ISO not registered" if mime in ISO_TYPES else "no exact match"
            print(f"{name:<22} {mime:<40} {status}")
    if not matched:
        raise SystemExit(f"Some types are absent from {entry}. See docs/dolphin.md for options.")
    print(f"All enabled samples match {entry}. Verify previews separately in Dolphin.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, configparser.Error, subprocess.SubprocessError, ValueError) as error:
        raise SystemExit(str(error)) from error
