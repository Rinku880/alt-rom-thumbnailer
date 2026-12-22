"""Normalized game identity and conservative Nintendo disc ID matching."""

import re
from dataclasses import dataclass


class InvalidDisc(ValueError):
    """The input is unsupported or lacks a trustworthy disc identity."""


@dataclass(frozen=True, slots=True)
class Game:
    platform: str
    format: str
    game_id: str
    region: str
    disc_number: int
    revision: int
    region_source: str = "id"


def decode_id6(raw: bytes) -> str:
    # Preserve case (e.g. GNHE5d). Never repair a bad ID into a different key.
    if not re.fullmatch(rb"[A-Za-z0-9]{6}", raw):
        raise InvalidDisc("Invalid Nintendo game ID")
    return raw.decode("ascii")


def infer_market(game_id: str, platform: str, revision: int) -> str:
    """Estimate the release market when only the ID and revision are accessible."""
    code = game_id[3]
    if platform == "gamecube" and (code == "W" or (code == "E" and revision >= 0x30)):
        return "Korea"
    if code in "EBN":
        return "USA"
    if code in "DFHILMPRSUV":
        return "PAL"
    if code in "KQT":
        return "Korea"
    # X/Y/Z span multiple regions. W can mean Taiwan or Europe on Wii.
    return {"J": "Japan", "A": "World"}.get(code, "Unknown")
