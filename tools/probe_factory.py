"""Run one native factory in a short-lived process with a disposable XDG home."""

import ctypes
from pathlib import Path
import sys


def generate(manager: str, source: Path, mime: str) -> bool:
    # Only use known ABIs. The desktop library already ships with the file
    # manager. This avoids requiring PyGObject inside a user-managed Python.
    library = {
        "nautilus": "libgnome-desktop-4.so.2",
        "nemo": "libcinnamon-desktop.so.4",
    }[manager]
    desktop = ctypes.CDLL(library)
    new = desktop.gnome_desktop_thumbnail_factory_new
    new.argtypes = [ctypes.c_int]
    new.restype = ctypes.c_void_p
    generate_thumbnail = desktop.gnome_desktop_thumbnail_factory_generate_thumbnail
    # GNOME Desktop 4 adds nullable GCancellable and GError** arguments.
    extra = (None, None) if manager == "nautilus" else ()
    generate_thumbnail.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_char_p] + [ctypes.c_void_p] * len(extra)
    generate_thumbnail.restype = ctypes.c_void_p

    # No save call or persistent cache entry. Both objects expire on process exit.
    factory = new(1)  # GNOME_DESKTOP_THUMBNAIL_SIZE_LARGE
    return bool(factory and generate_thumbnail(factory, source.as_uri().encode(), mime.encode("ascii"), *extra))


if __name__ == "__main__":
    try:
        ok = generate(sys.argv[1], Path(sys.argv[2]), sys.argv[3])
    except (AttributeError, ImportError, OSError):
        sys.exit(2)
    sys.exit(0 if ok else 1)
