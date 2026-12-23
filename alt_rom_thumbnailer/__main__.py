"""On-demand disc identification and local PNG previews."""

import argparse
import sqlite3
import sys
from dataclasses import asdict, replace
from pathlib import Path

from . import __version__, config, desktop, previews
from .formats import identify


def main() -> int:
    parser = argparse.ArgumentParser(prog=config.NAME, description=__doc__, allow_abbrev=False)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    inspect = commands.add_parser("identify", help="print disc identity as JSON without networking")
    inspect.add_argument("input", type=Path)
    thumb = commands.add_parser("thumbnail", help="write a PNG for one disc", allow_abbrev=False)
    thumb.add_argument("input", type=Path)
    thumb.add_argument("output", type=Path)
    thumb.add_argument("size", type=int, help="longest edge in pixels, 1 to 2048")
    thumb.add_argument("--offline", action="store_true", help="use only local and cached art")
    thumb.add_argument("--desktop", choices=desktop.MANAGERS, action="append", default=[], help=argparse.SUPPRESS)
    previews.add_exclusions(thumb)
    commands.add_parser("clear-cache", help="clear this program's cached artwork and misses")
    args = parser.parse_args()
    try:
        if args.command == "identify":
            import json

            print(json.dumps(asdict(identify(args.input)), sort_keys=True))
            return 0
        if args.command == "clear-cache":
            from .cache import clear

            clear(config.cache_dir())
            return 0
        if not 1 <= args.size <= 2048:
            raise ValueError("Size must be between 1 and 2048")
        desktop.validate_output(args.output, args.desktop)
        game = identify(args.input)
        excluded = previews.disabled_by(game.platform, game.format, args.excluded)
        if excluded:
            print(f"Preview disabled by {excluded}", file=sys.stderr)
            return 1
        settings = config.Settings.load()
        if args.offline:
            settings = replace(settings, online=False)

        from .artwork import resolve
        from .images import write_png

        image = resolve(game, settings)
        if image is None:
            print("No artwork available", file=sys.stderr)
            return 1
        write_png(image, args.output, args.size, temporary=bool(args.desktop))
        return 0
    except (OSError, ValueError, sqlite3.Error, ImportError) as error:
        print(f"{config.NAME}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
