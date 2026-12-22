"""Short SQLite transactions and bounded, cooperative locks across invocations."""

import fcntl
import os
import sqlite3
import stat
import time
import zlib
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

DATABASE = "art-v1.sqlite3"
MISS_TTL = 6 * 3600
MAX_ENTRIES = 4096
SLOTS = 2


def _check_private(path: Path, *, directory: bool = False) -> None:
    info = path.lstat()
    correct_kind = stat.S_ISDIR(info.st_mode) if directory else (
        stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    )
    if not correct_kind or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise ValueError(f"Unsafe cache path: {path}")


@contextmanager
def _connect(root: Path) -> Iterator[sqlite3.Connection]:
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    _check_private(root, directory=True)
    path = root / DATABASE
    try:
        path.touch(mode=0o600, exist_ok=False)
    except FileExistsError:
        pass
    _check_private(path)
    with closing(sqlite3.connect(path, timeout=0.5)) as db:
        db.execute("PRAGMA trusted_schema = OFF")
        db.execute("PRAGMA auto_vacuum = FULL")
        db.execute("""CREATE TABLE IF NOT EXISTS art (
                      key TEXT PRIMARY KEY, payload BLOB, expires INTEGER, used INTEGER NOT NULL
                      )""")
        db.execute("""CREATE TABLE IF NOT EXISTS backoff (
                      host TEXT PRIMARY KEY, until INTEGER NOT NULL
                      )""")
        yield db


class Cache:
    def __init__(self, root: Path, db: sqlite3.Connection, budget: int):
        self.root = root
        self.db = db
        self.budget = budget

    def lookup(self, key: str) -> bytes | None:
        """Return None for unknown, empty bytes for a confirmed, unexpired 404."""
        now = int(time.time())
        row = self.db.execute(
            "SELECT payload, used FROM art WHERE key = ? AND (expires IS NULL OR expires > ?)",
            (key, now),
        ).fetchone()
        if row is None:
            return None
        if row[0] and row[1] < now - 60:
            with self.db:
                self.db.execute("UPDATE art SET used = ? WHERE key = ?", (now, key))
        return row[0] or b""

    def forget(self, key: str) -> None:
        with self.db:
            self.db.execute("DELETE FROM art WHERE key = ?", (key,))

    def paused(self, host: str) -> bool:
        return self.db.execute(
            "SELECT 1 FROM backoff WHERE host = ? AND until > ?", (host, int(time.time()))
        ).fetchone() is not None

    def pause(self, host: str, delay: int) -> None:
        with self.db:
            self.db.execute(
                """INSERT INTO backoff VALUES (?, ?) ON CONFLICT(host)
                   DO UPDATE SET until = max(until, excluded.until)""",
                (host, int(time.time()) + delay),
            )

    def store(self, key: str, payload: bytes | None) -> None:
        """Only validated images and explicit HTTP misses reach this method."""
        if payload is not None and len(payload) > self.budget:
            return
        now = int(time.time())
        expires = now + MISS_TTL if payload is None else None
        with self.db:
            self.db.execute("DELETE FROM art WHERE expires <= ?", (now,))
            self.db.execute("INSERT OR REPLACE INTO art VALUES (?,?,?,?)", (key, payload, expires, now))
            # Read blob lengths without loading the artwork into Python.
            self.db.execute("""
                DELETE FROM art WHERE rowid IN (
                    SELECT id FROM (
                        SELECT rowid AS id, row_number() OVER newest AS rank,
                               sum(coalesce(length(payload), 0)) OVER newest AS total
                        FROM art WINDOW newest AS (ORDER BY used DESC, rowid DESC)
                    ) WHERE rank > ? OR total > ?
                )""", (MAX_ENTRIES, self.budget))

    @contextmanager
    def lock(self, key: str, deadline: float) -> Iterator[bool]:
        # Fixed stripes bound the number of lock files even with many distinct IDs.
        stripe = zlib.crc32(key.encode()) % 64
        with _acquire(self.root, [f"key-{stripe}"], deadline) as acquired:
            yield acquired

    def transfer_slot(self, deadline: float):
        return _acquire(self.root, [f"slot-{i}" for i in range(SLOTS)], deadline)


@contextmanager
def _acquire(root: Path, names: list[str], deadline: float) -> Iterator[bool]:
    while time.monotonic() < deadline:
        for name in names:
            fd = os.open(root / name, os.O_CREAT | os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
            try:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                yield True
                return
            finally:
                os.close(fd)
        time.sleep(0.025)
    yield False


@contextmanager
def open_cache(root: Path, budget: int) -> Iterator[Cache]:
    with _connect(root) as db:
        yield Cache(root, db, budget)


def clear(root: Path) -> None:
    """Never recurse into a directory or remove the desktop's thumbnail cache."""
    if not (root / DATABASE).exists():
        return
    with _connect(root) as db, db:
        db.execute("DELETE FROM art")
        db.execute("DELETE FROM backoff")
