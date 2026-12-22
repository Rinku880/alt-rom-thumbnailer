"""GameTDB artwork locations. No ROM file or filename crosses this boundary."""

from collections.abc import Iterator

from .config import Settings
from .identity import Game

HOST = "art.gametdb.com"
_KINDS = {"cover": "cover", "cover3d": "cover3D", "disc": "disc"}


def _languages(game: Game, pal_language: str) -> tuple[str, ...]:
    if game.region == "PAL":
        return (pal_language, "EN") if pal_language != "EN" else ("EN",)
    if game.region == "Japan" and game.game_id[3] == "W":
        return ("ZH", "JA")
    locale = {"USA": "US", "Japan": "JA", "Korea": "KO"}.get(game.region, "EN")
    return (locale,) if locale == "EN" else (locale, "EN")


def candidates(game: Game, settings: Settings) -> Iterator[str]:
    if game.platform not in {"wii", "gamecube"} or game.game_id.startswith(("RELS", "RABA")):
        return
    if game.platform == "gamecube" and game.game_id in {"DTLX01", "GNHE5d"}:
        return
    languages = _languages(game, settings.pal_language)
    for kind in settings.artwork:
        folder = _KINDS.get(kind)
        if folder is None:
            continue
        variants = [folder]
        if kind == "disc" and game.disc_number:
            variants.insert(0, f"disc{game.disc_number + 1}")
        for variant in variants:
            for language in languages:
                yield f"https://{HOST}/wii/{variant}/{language}/{game.game_id}.png"
