"""On-demand selection. Local overrides take priority over all remote artwork."""

import time
from collections.abc import Callable, Iterator
from urllib.parse import urlsplit

from PIL import Image

from . import config, gametdb
from .cache import Cache, open_cache
from .identity import Game
from .images import InvalidImage, decode, read_local

PROVIDERS: tuple[Callable[[Game, config.Settings], Iterator[str]], ...] = (gametdb.candidates,)
BUDGET_SECONDS = 4.0
MAX_REQUESTS = 4


def _local(game: Game, settings: config.Settings) -> Image.Image | None:
    root = config.artwork_dir() / game.platform
    for suffix in ("", *(f".{kind}" for kind in settings.artwork)):
        try:
            return read_local(root / f"{game.game_id}{suffix}.png")
        except (OSError, InvalidImage):
            continue
    return None


def _cached(cache: Cache, url: str) -> tuple[bool, Image.Image | None]:
    data = cache.lookup(url)
    if data is None:
        return False, None
    if not data:
        return True, None
    try:
        return True, decode(data)
    except InvalidImage:
        cache.forget(url)
        return False, None


def _remote(cache: Cache, urls: list[str], online: bool) -> Image.Image | None:
    deadline = time.monotonic() + BUDGET_SECONDS
    remaining = MAX_REQUESTS if online else 0
    for url in urls:
        known, image = _cached(cache, url)
        if image is not None:
            return image
        if known or not remaining or time.monotonic() >= deadline:
            continue
        host = urlsplit(url).netloc
        if cache.paused(host):
            continue
        with cache.lock(url, deadline) as acquired:
            if not acquired:
                continue
            # A different process may have just finished this transfer.
            known, image = _cached(cache, url)
            if image is not None:
                return image
            if known:
                continue
            # Keep HTTP and TLS modules off local and cached preview paths.
            from . import network

            try:
                with cache.transfer_slot(deadline) as available:
                    if not available or cache.paused(host):
                        continue
                    remaining -= 1
                    data = network.download(url, deadline)
                if data is None:
                    cache.store(url, None)
                    continue
                image = decode(data)
                cache.store(url, data)
                return image
            except network.TemporaryFailure as error:
                # Stop networking for this request, but keep looking for offline hits.
                if error.delay:
                    cache.pause(host, error.delay)
                remaining = 0
            except InvalidImage:
                remaining = 0
    return None


def resolve(game: Game, settings: config.Settings) -> Image.Image | None:
    local = _local(game, settings)
    if local is not None:
        return local
    urls = [url for provider in PROVIDERS for url in provider(game, settings)]
    if not urls:
        return None
    with open_cache(config.cache_dir(), settings.cache_mib * 1024**2) as cache:
        return _remote(cache, urls, settings.online)
