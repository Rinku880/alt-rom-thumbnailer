"""Compare the desktop's MIME choices with the installed descriptor.

Only synthetic inputs are used. No desktop services or artwork providers are requested.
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


def detect(sample: Path, *, gio: bool = False) -> str:
    finder = None if gio else qt_finder()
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


def read_entry(path: Path, group: str = "Thumbnailer Entry") -> configparser.SectionProxy:
    config = configparser.ConfigParser(interpolation=None)
    with path.open(encoding="utf-8") as stream:
        config.read_file(stream)
    if group not in config:
        raise ValueError(f"No thumbnailer entry in {path}")
    return config[group]


def mime_types(section: configparser.SectionProxy) -> set[str]:
    return set(section.get("MimeType", "").split(";")) - {""}


def show_conflicts(entry: Path, types: set[str], *, all_handlers: bool = False) -> None:
    """Find exact MIME overlaps in standard descriptors, without executing them."""
    roots = (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(os.pathsep)
    directories = [entry.parent] + [Path(root) / "thumbnailers" for root in roots if os.path.isabs(root)]
    if all_handlers:
        directories += [d.parent / "xfce4/thumbnailers" for d in directories]
    seen = {entry.name}
    print("Possible overlaps in standard thumbnailers. Native KDE plugins and enabled state are separate.")
    found = False
    for directory in dict.fromkeys(directories):
        candidates = sorted(directory.glob("*.thumbnailer"))
        if all_handlers:
            candidates += sorted(directory.glob("*.service"))
        for path in candidates:
            if path == entry or (not all_handlers and path.name in seen) or not path.is_file():
                continue
            if path.stat().st_size > 1024 * 1024:
                print(f"Skipped large descriptor {path}")
                continue
            seen.add(path.name)  # Earlier XDG directories shadow the same basename.
            try:
                service = path.suffix == ".service"
                other = read_entry(path, "Specialized Thumbnailer" if service else "Thumbnailer Entry")
            except (OSError, configparser.Error, ValueError) as error:
                print(f"Skipped {path} ({error})")
                continue
            claimed = set(other.get("MimeTypes", "").split(";")) if service else mime_types(other)
            overlap = types & claimed
            if overlap and (service or other.get("Exec")):
                found = True
                print(path)
                print("  " + ", ".join(sorted(overlap)))
    if not found:
        print("No other standard entry with an exact MIME match found.")
    print("See docs/file-managers.md for plugin settings, precedence and sandbox limits.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--all", action="store_true", help="probe all disc formats instead of RVZ alone")
    mode.add_argument("--conflicts", action="store_true", help="list standard entries sharing exact MIME types")
    mode.add_argument("--all-conflicts", action="store_true", help="include duplicate names and Tumbler services")
    parser.add_argument("--gio", action="store_true", help="use GIO even when a KDE MIME finder is installed")
    args = parser.parse_args()
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share")
    entry = data / "thumbnailers" / f"{NAME}.thumbnailer"
    section = read_entry(entry)
    types = mime_types(section)
    if args.conflicts or args.all_conflicts:
        show_conflicts(entry, types, all_handlers=args.all_conflicts)
        return
    flags = shlex.split(section.get("Exec", ""))
    excluded = {name for name in previews.EXCLUSIONS if f"--no-{name}" in flags}
    finder = None if args.gio else qt_finder()
    print(f"Using {finder} (Qt)" if finder else "Using GIO. Qt and COSMIC MIME results may differ.")
    matched = True
    with TemporaryDirectory() as tmp:
        for name, image in probes(args.all):
            sample = Path(tmp) / name
            sample.write_bytes(image)
            mime = detect(sample, gio=args.gio)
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
    print(f"All enabled samples match {entry}. Verify previews separately in the file manager.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, configparser.Error, subprocess.SubprocessError, ValueError) as error:
        raise SystemExit(str(error)) from error
