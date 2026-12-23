"""Native file manager contracts for the shared XDG thumbnailer entry."""

import argparse
from dataclasses import dataclass
from pathlib import Path
import re
import shutil


@dataclass(frozen=True)
class Manager:
    label: str
    commands: tuple[str, ...]
    output_pattern: str
    probe_factory: bool = False


MANAGERS = {
    "dolphin": Manager("KDE Dolphin", ("dolphin", "dolphin6"), r".+\.png"),
    "cosmic": Manager("COSMIC Files", ("cosmic-files",), r"cosmic-files-[A-Za-z0-9]{6,32}"),
    "nautilus": Manager("Nautilus", ("nautilus",), r"\.gnome_desktop_thumbnail\.[A-Za-z0-9]{6}",
                        probe_factory=True),
    "nemo": Manager("Nemo", ("nemo",), r"\.(?:gnome|cinnamon)_desktop_thumbnail\.[A-Za-z0-9]{6}",
                    probe_factory=True),
    "thunar": Manager("Thunar", ("thunar", "Thunar"), r"tumbler-[A-Za-z0-9]{6}\.png"),
}


def detect() -> set[str]:
    """Look in the installing environment, including a Distrobox's own PATH."""
    return {name for name, spec in MANAGERS.items() if any(shutil.which(cmd) for cmd in spec.commands)}


def add_options(parser: argparse.ArgumentParser) -> None:
    group = parser.add_argument_group("file managers (one shared XDG registration)")
    group.add_argument("--file-manager", choices=MANAGERS, action="append", default=[],
                       help="select explicitly instead of auto-detection, repeat for multiple managers")
    for name, spec in MANAGERS.items():
        options = [f"--no-{name}"]
        if name == "cosmic":
            options.append("--no-cosmic-files")
        group.add_argument(*options, dest="skip", action="append_const", const=name, default=[],
                           help=f"exclude {spec.label} from the installation")


def select(requested: list[str], skip: list[str]) -> frozenset[str]:
    if set(requested).intersection(skip):
        raise ValueError("A file manager cannot be both requested and excluded")
    selected = (set(requested) if requested else detect()) - set(skip)
    if not selected:
        raise ValueError("No file manager selected. Check PATH or use --file-manager. "
                         "Use --uninstall to remove a previous installation.")
    return frozenset(selected)


def executable(path: Path, targets: frozenset[str]) -> str:
    """COSMIC reads argv[0] literally. KIO and GLib expand percent escapes."""
    value = str(path)
    if not value.isprintable() or '"' in value or "\\" in value:
        raise ValueError("Unsupported character in thumbnailer executable path")
    if "cosmic" in targets:
        if "%" in value and len(targets) > 1:
            raise ValueError("COSMIC and other targets need a shared launcher path without %")
        return value
    return value.replace("%", "%%")


def entry_options(targets: frozenset[str]) -> str:
    """Tumbler 4.18+ has its own switch within the shared entry."""
    if "thunar" not in targets:
        return "\n[X-Tumbler Settings]\nDisabled=true\n"
    return ""


def validate_output(path: Path, targets: list[str]) -> None:
    """Decline excluded requests before identifying a game or fetching artwork."""
    if not targets:
        return  # Direct CLI use retains the ordinary PNG rules.
    # Older Tumbler versions ignore the native Disabled key. Its temporary
    # name is more specific than the generic .png contract accepted by KIO.
    if re.fullmatch(MANAGERS["thunar"].output_pattern, path.name) and "thunar" not in targets:
        raise ValueError("Tumbler previews are disabled")
    if not any(re.fullmatch(MANAGERS[name].output_pattern, path.name) for name in targets):
        raise ValueError("Unexpected temporary output for the selected file managers")
