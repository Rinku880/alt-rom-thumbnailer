#!/usr/bin/env python3
"""Install a Python zipapp and an XDG thumbnailer entry for this user."""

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

from alt_rom_thumbnailer import desktop, previews


NAME = "alt-rom-thumbnailer"
PACKAGE = Path(__file__).resolve().parent / "alt_rom_thumbnailer"
LICENSE = Path(__file__).resolve().with_name("LICENSE")
# Dolphin derives the settings label from the first type. Keep RVZ first when enabled.
FORMAT_TYPES = {
    "rvz": ("application/x-rvz", "application/x-rvz-image"),
    "wia": ("application/x-wia", "application/x-wia-image"),
    "gcz": ("application/x-gcz", "application/x-gcz-image"),
    "wbfs": ("application/x-wbfs",),
    "ciso": ("application/x-ciso", "application/x-wbi"),
    "wdf": ("application/x-wdf",),
}
# Other applications handle these types too. KIO will not retry a rejected file.
COMPRESSED_ISO = "application/x-compressed-iso"
ISO_TYPES = (
    "application/vnd.efi.iso",
    "application/x-cd-image",
    "application/x-iso9660-image",
    COMPRESSED_ISO,
)
FACTORY_PROBE = PACKAGE.parent / "tools/probe_factory.py"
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


def entry_marker(entry: Path) -> bytes:
    return b"# XDG entry " + hashlib.sha256(os.fsencode(entry)).hexdigest().encode() + b"\n"


def verify_pair(launcher: Path, entry: Path, program: bytes | None, descriptor: bytes | None) -> None:
    """One user-local command must not be repointed from a second XDG home."""
    if program is None and descriptor is None:
        return
    if program:
        body = program.split(b"\n", 2)[2]
        if body.startswith(b"# XDG entry ") and not body.startswith(entry_marker(entry)):
            raise ValueError("This launcher belongs to another XDG_DATA_HOME. Use the original environment.")
        if descriptor is None and body.startswith(entry_marker(entry)):
            return  # A missing entry can be restored at its recorded path.
    if program and descriptor:
        # Legacy launchers have no entry marker. Verify the pair using Exec.
        paths = {str(launcher), str(launcher).replace("%", "%%")}
        if any(f'\nExec="{path}" thumbnail '.encode() in descriptor for path in paths):
            return
    raise ValueError("Incomplete or mismatched installation. Check HOME and XDG_DATA_HOME before retrying.")


def launcher_bytes(entry: Path | None = None) -> bytes:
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
    marker = entry_marker(entry) if entry else b""
    result = managed(shebang + marker + archive.getvalue())
    if len(result) > MAX_INSTALL_SIZE:
        raise ValueError("Unexpectedly large application archive")
    return result


def mime_types(excluded: frozenset[str], generic_iso: bool) -> list[str]:
    """Trim dedicated types while keeping shared routes for enabled readers."""
    if excluded - previews.EXCLUSIONS.keys():
        raise ValueError("Unknown preview exclusion")
    formats = previews.FORMATS.keys() - excluded
    consoles = previews.CONSOLES.keys() - excluded
    if not formats or not consoles:
        raise ValueError("Keep at least one format and one console, or use --uninstall")

    types = [mime for name, group in FORMAT_TYPES.items() if name in formats for mime in group]
    if formats - {"rvz"}:
        # The converter and the desktop can use one MIME type for multiple layouts.
        types.append("application/x-nintendo-disc-container")
        # A Wii CISO may be classified as GameCube, and a GameCube WDF as Wii.
        # Only the inner signature is reliable for these shared routes.
        shared_formats = formats - {"rvz", "iso"}
        for console in previews.CONSOLES:
            if console in consoles or shared_formats:
                types.append(f"application/x-{console}-rom")
    if "iso" in formats:
        if "wii" in consoles:
            types.append("application/x-wii-iso-image")
        if "gamecube" in consoles:
            types.extend(("application/x-gamecube-iso-image", "application/x-gcm"))
        if generic_iso:
            types.extend(mime for mime in ISO_TYPES if mime != COMPRESSED_ISO or "ciso" in formats)
    return types


def descriptor_bytes(
    launcher: Path, *, targets: frozenset[str] = frozenset({"dolphin"}),
    excluded: frozenset[str] = frozenset(), generic_iso: bool = True, offline: bool = False,
    probe_mime: str | None = None,
) -> bytes:
    if not targets or not targets.issubset(desktop.MANAGERS):
        raise ValueError("Invalid file manager selection")
    path = desktop.executable(launcher, targets)
    types = [probe_mime] if probe_mime else mime_types(excluded, generic_iso)
    # Pass only fixed options, in a stable order. Shared types also need a
    # post-identification check before loading artwork or using the network.
    flags = "".join(f" --no-{name}" for name in previews.EXCLUSIONS if name in excluded)
    if offline:
        flags += " --offline"
    flags += "".join(f" --desktop {name}" for name in desktop.MANAGERS if name in targets)
    # KIO handles each field code as an argument. Quoting the fields a second
    # time breaks filenames with spaces on older releases.
    content = (
        "[Thumbnailer Entry]\n"
        f'Exec="{path}" thumbnail{flags} %i %o %s\n'
        f'MimeType={";".join(types)};\n'
    )
    return managed((content + desktop.entry_options(targets)).encode())


def probe_factory(manager: str, launcher: Path, program: bytes) -> str | None:
    """Ask the installed desktop library to render a private synthetic sample offline."""
    from PIL import Image

    launcher.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=launcher.parent) as tmp:
        root = Path(tmp)
        app = root / NAME
        app.write_bytes(program)
        app.chmod(0o700)
        data = root / "data"
        art = data / NAME / "artwork/wii/TSTP01.png"
        art.parent.mkdir(parents=True)
        Image.new("RGB", (48, 64), "blue").save(art)
        source = root / "Synthetic disc.iso"
        source.write_bytes(b"TSTP01".ljust(24, b"\0") + bytes.fromhex("5d1c9ea3") + bytes(100))
        # A unique MIME ensures no other installed helper receives the request.
        mime = "application/x-alt-rom-thumbnailer-probe-" + root.name
        entry = data / "thumbnailers" / f"{NAME}.thumbnailer"
        entry.parent.mkdir()
        entry.write_bytes(descriptor_bytes(app, targets=frozenset({manager}), offline=True, probe_mime=mime))
        # Both factories put the child's launch error in their GLib debug log.
        # Keep it private. The log can contain user paths and environment values.
        env = dict(os.environ, XDG_DATA_HOME=str(data), XDG_CONFIG_HOME=str(root / "config"),
                   XDG_CACHE_HOME=str(root / "cache"), GSETTINGS_BACKEND="memory",
                   G_MESSAGES_DEBUG="CinnamonDesktop GnomeDesktop")
        try:
            result = subprocess.run(
                [sys.executable, "-I", FACTORY_PROBE, manager, source, mime],
                cwd=root, env=env, timeout=15, capture_output=True,
            )
        except subprocess.TimeoutExpired:
            return "the native thumbnail factory timed out"
        if result.returncode == 2:
            return "the native desktop library or required API is unavailable"
        if result.returncode:
            # Seeing bwrap in the command alone does not establish a launch failure.
            failed_exec = b"bwrap: execvp " + os.fsencode(app) + b": "
            for log in (result.stdout, result.stderr):
                if log and failed_exec in log:
                    return ("Bubblewrap could not start the user-local thumbnailer. "
                            "Automatic previews are unavailable in this sandbox")
            return "the desktop could not generate the offline test image. The cause is unknown"
    return None


def compatible_targets(targets: frozenset[str], launcher: Path, program: bytes) -> frozenset[str]:
    enabled = set(targets)
    for name in sorted(targets):
        manager = desktop.MANAGERS[name]
        if manager.probe_factory:
            reason = probe_factory(name, launcher, program)
            if reason:
                print(f"Skipping {manager.label} because {reason}. See docs/file-managers.md.", file=sys.stderr)
                enabled.remove(name)
            else:
                print(f"{manager.label} passed the native offline thumbnail test.")
    if not enabled:
        raise ValueError("No selected file manager passed the compatibility check. Existing installation left unchanged.")
    return frozenset(enabled)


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


def configure(
    uninstall: bool = False, *, targets: frozenset[str] = frozenset({"dolphin"}),
    excluded: frozenset[str] = frozenset(),
    generic_iso: bool = True, offline: bool = False,
) -> frozenset[str]:
    home = Path.home()
    data = Path(os.environ.get("XDG_DATA_HOME") or home / ".local/share")
    if not home.is_absolute() or not data.is_absolute():
        raise ValueError("HOME and XDG_DATA_HOME must be absolute")
    launcher = home / ".local/bin" / NAME
    entry = data / "thumbnailers" / f"{NAME}.thumbnailer"
    old_launcher, old_entry = previous(launcher), previous(entry)
    verify_pair(launcher, entry, old_launcher, old_entry)
    if uninstall:
        first = (entry, old_entry, None, False)
        second = (launcher, old_launcher, None, True)
    else:
        program = launcher_bytes(entry)
        targets = compatible_targets(targets, launcher, program)
        descriptor = descriptor_bytes(
            launcher, targets=targets, excluded=excluded, generic_iso=generic_iso, offline=offline,
        )
        first = (launcher, old_launcher, program, True)
        second = (entry, old_entry, descriptor, False)

    # Publish the entry last and remove it first. Restore the first file on error.
    change(*first, verify=not uninstall)
    try:
        change(*second)
    except BaseException:
        path, old, new, executable = first
        change(path, new, old, executable)
        raise
    return frozenset() if uninstall else targets


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Install previews for detected file managers. ISO is enabled by default.",
        epilog="Each install replaces the previous selection. Repeat exclusions on updates.",
        allow_abbrev=False,
    )
    parser.add_argument("--uninstall", action="store_true", help="remove the managed executable and preview entry")
    parser.add_argument("--no-generic-iso", action="store_true",
                        help="leave generic ISO types to other handlers but keep Nintendo-specific ISO previews")
    parser.add_argument("--no-online", "--offline", dest="offline", action="store_true",
                        help="limit automatic previews to local and cached artwork")
    desktop.add_options(parser)
    previews.add_exclusions(parser)
    # Keep old update scripts working. ISO is already included by default.
    parser.add_argument("--iso", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.uninstall and (args.file_manager or args.skip or args.excluded or args.no_generic_iso
                           or args.offline or args.iso):
        parser.error("--uninstall cannot be combined with installation options")
    if args.iso and ("iso" in args.excluded or args.no_generic_iso):
        parser.error("--iso cannot be combined with --no-iso or --no-generic-iso")
    if sys.version_info < (3, 11):
        parser.error("Python 3.11 or newer is required")
    try:
        targets = frozenset() if args.uninstall else desktop.select(args.file_manager, args.skip)
        targets = configure(
            args.uninstall, targets=targets, excluded=frozenset(args.excluded),
            generic_iso=not args.no_generic_iso, offline=args.offline,
        )
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        parser.exit(1, f"{NAME}: {exc}\n")
    if args.uninstall:
        print("Uninstalled. Restart your file managers to reload the thumbnailer list.")
        return
    print("Installed for " + ", ".join(desktop.MANAGERS[name].label for name in sorted(targets)) + ".")
    print("Other applications can also discover the shared XDG entry. See docs/file-managers.md.")
    if "dolphin" in targets:
        print("Check Interface → Previews in Dolphin settings.")
    if "nautilus" in targets:
        print("Check Nautilus preview preferences. Normal sandboxed GNOME builds cannot run this helper.")
    if "nemo" in targets:
        print("Check Nemo's preview size limit before opening multi-gigabyte discs.")
    if "thunar" in targets:
        print("Thunar requires Tumbler with its DesktopThumbnailer plugin.")
    if not args.no_generic_iso and "iso" not in args.excluded:
        print("Generic ISO previews enabled. Use --no-generic-iso to leave those types to other handlers.")
    print("Restart your file managers and thumbnail services to reload the entry.")


if __name__ == "__main__":
    main()
