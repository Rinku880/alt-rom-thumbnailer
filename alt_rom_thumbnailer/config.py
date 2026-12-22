"""Small, strict XDG configuration. Never fall back to online on a bad file."""

import os
from dataclasses import dataclass
from pathlib import Path

NAME = "alt-rom-thumbnailer"
ARTWORK = ("cover", "cover3d", "disc", "title", "icon")
PAL_LANGUAGES = ("EN", "IT", "FR", "DE", "ES", "NL", "PT", "RU")


def _directory(variable: str, fallback: str) -> Path:
    base = Path(os.environ.get(variable) or Path.home() / fallback)
    if not base.is_absolute():
        raise ValueError(f"{variable} must be absolute")
    return base / NAME


def cache_dir() -> Path:
    return _directory("XDG_CACHE_HOME", ".cache")


def artwork_dir() -> Path:
    return _directory("XDG_DATA_HOME", ".local/share") / "artwork"


def config_path() -> Path:
    return _directory("XDG_CONFIG_HOME", ".config") / "config.toml"


@dataclass(frozen=True, slots=True)
class Settings:
    online: bool = True
    artwork: tuple[str, ...] = ("cover", "disc")
    pal_language: str = "EN"
    cache_mib: int = 128

    @classmethod
    def load(cls) -> "Settings":
        try:
            with config_path().open("rb") as stream:
                raw = stream.read(16385)
        except FileNotFoundError:
            return cls()
        if len(raw) > 16384:
            raise ValueError("config.toml exceeds 16 KiB")
        import tomllib

        values = tomllib.loads(raw.decode("utf-8"))
        defaults = cls()
        online = values.pop("online", defaults.online)
        kinds = values.pop("artwork", list(defaults.artwork))
        language = values.pop("pal_language", defaults.pal_language)
        limit = values.pop("cache_mib", defaults.cache_mib)
        if values:
            raise ValueError(f"Unknown settings: {', '.join(values)}")
        if type(online) is not bool:
            raise ValueError("online must be true or false")
        if (not isinstance(kinds, list) or not kinds or any(k not in ARTWORK for k in kinds)
                or len(kinds) != len(set(kinds))):
            raise ValueError(f"Choose one or more distinct artwork types from {ARTWORK}")
        if language not in PAL_LANGUAGES:
            raise ValueError(f"Choose pal_language from {PAL_LANGUAGES}")
        if type(limit) is not int or not 1 <= limit <= 1024:
            raise ValueError("cache_mib must be an integer from 1 to 1024")
        return cls(online, tuple(kinds), language, limit)
