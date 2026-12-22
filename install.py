#!/usr/bin/env python3
"""Install a Python zipapp and a KDE thumbnailer entry for this user."""

import argparse
import hashlib
import io
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import zipfile


NAME = "alt-rom-thumbnailer"
PACKAGE = Path(__file__).resolve().parent / "alt_rom_thumbnailer"
LICENSE = Path(__file__).resolve().with_name("LICENSE")
# Keep the first type stable. Dolphin uses its description for the settings row.
NINTENDO_TYPES = (
    "application/x-rvz",
    "application/x-rvz-image",
    "application/x-nintendo-disc-container",
    "application/x-wii-rom",
    "application/x-gamecube-rom",
    "application/x-wii-iso-image",
    "application/x-gamecube-iso-image",
    "application/x-gcm",
    "application/x-gcz",
    "application/x-gcz-image",
    "application/x-wia",
    "application/x-wia-image",
    "application/x-wbfs",
    "application/x-ciso",
    "application/x-wbi",
    "application/x-wdf",
)
# Other applications handle these types too. KIO will not retry a rejected file.
ISO_TYPES = (
    "application/vnd.efi.iso",
    "application/x-cd-image",
    "application/x-iso9660-image",
    "application/x-compressed-iso",
)
MAX_INSTALL_SIZE = 8 * 1024 * 1024


def managed(content: bytes) -> bytes:
    """Keep the first line (shebang or KConfig group) intact and detect local edits."""
    header, body = content.split(b"\n", 1)
    digest = hashlib.sha256(content).hexdigest()
    return header + f"\n# Managed by {NAME} v1 {digest}\n".encode() + body


def previous(path: Path) -> bytes | None:
    """Never adopt an unrelated file, a link, or a manually edited installation."""
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    if (stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
            and info.st_nlink == 1 and info.st_size <= MAX_INSTALL_SIZE):
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            data = stream.read(MAX_INSTALL_SIZE + 1)
        parts = data.split(b"\n", 2)
        if len(data) <= MAX_INSTALL_SIZE and len(parts) == 3:
            if managed(parts[0] + b"\n" + parts[2]) == data:
                return data
    raise ValueError(f"Refusing to change an unrecognized or modified file: {path}")


def launcher_bytes() -> bytes:
    # Resolving symlinks here would silently bypass a virtual environment.
    interpreter = sys.executable
    shebang = os.fsencode(f"#!{interpreter} -I\n")
    if not os.path.isabs(interpreter) or any(c.isspace() for c in interpreter) or len(shebang) > 255:
        raise ValueError("Choose a shorter absolute Python interpreter path without whitespace")
    check_pillow = (
        "import sys; from PIL import features; from PIL.Image import Resampling; "
        "sys.exit(not features.check_codec('zlib'))"
    )
    probe = subprocess.run(
        [interpreter, "-I", "-c", check_pillow],
        timeout=15,
        stderr=subprocess.DEVNULL,
    )
    if probe.returncode:
        raise ValueError("Python -I needs a current Pillow with PNG support. Use a persistent virtual environment.")

    # Include the project's license and modules, never a local venv, tests or caches.
    files = sorted(PACKAGE.glob("*.py"))
    if not {"__init__.py", "__main__.py"}.issubset(p.name for p in files):
        raise ValueError(f"Incomplete source package: {PACKAGE}")
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as app:
        app.write(LICENSE, "LICENSE")
        app.writestr("__main__.py", 'import runpy\nrunpy.run_module("alt_rom_thumbnailer", run_name="__main__")\n')
        for path in files:
            if path.is_symlink() or not path.is_file():
                raise ValueError(f"Invalid source module: {path}")
            app.write(path, f"alt_rom_thumbnailer/{path.name}")
    result = managed(shebang + archive.getvalue())
    if len(result) > MAX_INSTALL_SIZE:
        raise ValueError("Unexpectedly large application archive")
    return result


def descriptor_bytes(launcher: Path, iso: bool) -> bytes:
    path = str(launcher)
    if not path.isprintable() or '"' in path or "\\" in path:
        raise ValueError("Unsupported character in thumbnailer executable path")
    types = NINTENDO_TYPES + (ISO_TYPES if iso else ())
    # KIO handles each field code as an argument. Quoting the fields a second
    # time breaks filenames with spaces on older releases.
    content = (
        "[Thumbnailer Entry]\n"
        f'Exec="{path.replace("%", "%%")}" thumbnail %i %o %s\n'
        f'MimeType={";".join(types)};\n'
    )
    return managed(content.encode())


def change(path: Path, old: bytes | None, new: bytes | None, executable: bool, *, verify: bool = False) -> None:
    if new is None:
        if old is not None:
            if previous(path) != old:
                raise ValueError(f"File changed during removal: {path}")
            path.unlink()
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    staging = Path(stream.name)
    try:
        with stream:
            stream.write(new)
            os.fchmod(stream.fileno(), 0o700 if executable else 0o600)
        if verify:
            subprocess.run([staging, "--help"], check=True, timeout=15, stdout=subprocess.DEVNULL)
        if old is None:
            os.link(staging, path)  # Atomic, fails if another file appeared.
        elif previous(path) == old:
            os.replace(staging, path)
        else:
            raise ValueError(f"File changed during installation: {path}")
    finally:
        staging.unlink(missing_ok=True)


def configure(uninstall: bool = False, iso: bool = False) -> None:
    home = Path.home()
    data = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share")
    if not home.is_absolute() or not data.is_absolute():
        raise ValueError("HOME and XDG_DATA_HOME must be absolute")
    launcher = home / ".local/bin" / NAME
    entry = data / "thumbnailers" / f"{NAME}.thumbnailer"
    old_launcher, old_entry = previous(launcher), previous(entry)
    if uninstall:
        first = (entry, old_entry, None, False)
        second = (launcher, old_launcher, None, True)
    else:
        first = (launcher, old_launcher, launcher_bytes(), True)
        second = (entry, old_entry, descriptor_bytes(launcher, iso), False)

    # Publish the entry last and remove it first. Restore the first file on error.
    change(*first, verify=not uninstall)
    try:
        change(*second)
    except BaseException:
        path, old, new, executable = first
        change(path, new, old, executable)
        raise


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--iso", action="store_true", help="also handle generic and compressed ISO MIME types")
    mode.add_argument("--uninstall", action="store_true", help="remove only the managed executable and thumbnailer entry")
    args = parser.parse_args()
    if sys.version_info < (3, 11):
        parser.error("Python 3.11 or newer is required")
    try:
        configure(args.uninstall, args.iso)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"{NAME}: {exc}\n")
    print("Uninstalled." if args.uninstall else "Installed. Check Interface → Previews in Dolphin settings.")
    print("Fully restart Dolphin to reload its thumbnailer list.")


if __name__ == "__main__":
    main()
