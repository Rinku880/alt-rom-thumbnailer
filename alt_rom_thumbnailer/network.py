"""One bounded HTTPS GET. No redirects, cookies, proxies or ambient credentials."""

import http.client
import signal
import time
from contextlib import contextmanager
from threading import current_thread, main_thread
from urllib.parse import urlsplit

from . import __version__
from .images import MAX_BYTES


class TemporaryFailure(Exception):
    """The result is unknown. A later invocation may succeed."""

    def __init__(self, delay: int = 0):
        super().__init__("Temporary artwork failure")
        self.delay = delay


def _expired(*_args):
    raise TimeoutError("Artwork request deadline exceeded")


@contextmanager
def _wall_timeout(seconds: float):
    # Socket timeouts alone reset after each read. This one-shot CLI also bounds
    # DNS resolution and slow trickles on the main Linux thread.
    if current_thread() is not main_thread() or signal.getitimer(signal.ITIMER_REAL)[0]:
        yield
        return
    old = signal.signal(signal.SIGALRM, _expired)
    try:
        signal.setitimer(signal.ITIMER_REAL, seconds)
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def download(url: str, deadline: float) -> bytes | None:
    """Return None only on HTTP 404. Treat every other failure as temporary."""
    remaining = deadline - time.monotonic()
    try:
        target = urlsplit(url)
        if (remaining <= 0 or target.scheme != "https" or not target.hostname
                or target.netloc != target.hostname or target.query or target.fragment):
            raise TemporaryFailure
        with _wall_timeout(remaining):
            conn = http.client.HTTPSConnection(target.hostname, timeout=min(2.0, remaining))
            try:
                conn.request("GET", target.path, headers={
                    "User-Agent": f"alt-rom-thumbnailer/{__version__} (+https://github.com/Rinku880/alt-rom-thumbnailer)",
                    "Accept": "image/png",
                })
                with conn.getresponse() as response:
                    if response.status == 404:
                        return None
                    if response.status in (429, 503):
                        delay = response.getheader("Retry-After", "")
                        seconds = int(delay) if delay.isdecimal() and len(delay) <= 6 else 60
                        raise TemporaryFailure(max(15, min(seconds, 3600)))
                    if response.status >= 500:
                        raise TemporaryFailure(15)
                    if response.status != 200 or response.getheader("Content-Encoding", "identity") != "identity":
                        raise TemporaryFailure
                    length = response.getheader("Content-Length")
                    if length is not None:
                        if not length.isascii() or not length.isdecimal() or not 0 < int(length) <= MAX_BYTES:
                            raise TemporaryFailure
                    data = response.read(MAX_BYTES + 1)
                    if not data or len(data) > MAX_BYTES or (length and len(data) != int(length)):
                        raise TemporaryFailure
                    return data
            finally:
                conn.close()
    except (OSError, http.client.HTTPException) as exc:
        raise TemporaryFailure(10) from exc
    except ValueError as exc:
        raise TemporaryFailure from exc
