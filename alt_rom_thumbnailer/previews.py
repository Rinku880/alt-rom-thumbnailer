"""Preview exclusions shared by the installer, thumbnail command and diagnostics."""

import argparse
from collections.abc import Collection

FORMATS = {
    "rvz": "RVZ",
    "iso": "raw ISO, GCM, RVM and NKit ISO",
    "wia": "WIA",
    "gcz": "GCZ and NKit GCZ",
    "wbfs": "WBFS",
    "ciso": "Nintendo CISO and WBI",
    "wdf": "WDF",
}
CONSOLES = {"wii": "Wii", "gamecube": "GameCube"}
EXCLUSIONS = {**FORMATS, "nkit": "recognized NKit v1 ISO and GCZ", **CONSOLES}


def add_exclusions(parser: argparse.ArgumentParser) -> None:
    group = parser.add_argument_group("preview exclusions (can be combined)")
    for name, description in EXCLUSIONS.items():
        group.add_argument(
            f"--no-{name}", dest="excluded", action="append_const", const=name, default=[],
            help=f"skip {description} previews",
        )


def disabled_by(platform: str, container: str, excluded: Collection[str]) -> str | None:
    """Check the parsed identity even if a shared MIME type launched the helper."""
    for name in (platform, *container.split(".")):
        if name in excluded:
            return f"--no-{name}"
    return None
