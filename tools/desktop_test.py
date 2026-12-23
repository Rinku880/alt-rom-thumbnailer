"""Set up a fresh offline preview test inside the current host or Distrobox."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw

from alt_rom_thumbnailer import desktop
from tests.fixtures import samples

ROOT = Path(__file__).resolve().parents[1]


def environment(home: Path) -> dict[str, str]:
    # Preserve the display, Wayland runtime and PATH. Isolate settings and helpers.
    env = dict(os.environ, HOME=str(home), XDG_DATA_HOME=str(home / ".local/share"),
               XDG_CACHE_HOME=str(home / ".cache"), XDG_CONFIG_HOME=str(home / ".config"),
               XDG_STATE_HOME=str(home / ".local/state"), XDG_DATA_DIRS="/usr/local/share:/usr/share",
               XDG_CONFIG_DIRS="/etc/xdg", GSETTINGS_BACKEND="keyfile")
    auth = Path.home() / ".Xauthority"
    if "XAUTHORITY" not in env and auth.is_file():
        env["XAUTHORITY"] = str(auth)
    env.pop("DBUS_SESSION_BUS_ADDRESS", None)
    env.pop("DBUS_STARTER_ADDRESS", None)
    env.pop("DBUS_STARTER_BUS_TYPE", None)
    return env


def prepare(manager: str) -> tuple[Path, dict[str, str]]:
    # Keep the results for inspection. Never recursively delete a folder that a
    # user may have opened or copied other files into during their test.
    home = Path(tempfile.mkdtemp(prefix="alt-rom-test-", dir=Path.home()))
    print(f"Private test home (retained for inspection)  {home}", flush=True)
    env = environment(home)
    data = Path(env["XDG_DATA_HOME"])
    packages = data / "mime/packages"
    packages.mkdir(parents=True)
    for name in ("rvz", "disc-images"):
        shutil.copyfile(ROOT / f"contrib/alt-rom-thumbnailer-{name}.xml", packages / f"{name}.xml")
    subprocess.run(["update-mime-database", packages.parent], env=env, check=True, timeout=30)
    folder = home / "Discs"
    folder.mkdir()
    for platform, label, color in (("wii", "Wii", "blue"), ("gamecube", "GC", "red")):
        art = data / "alt-rom-thumbnailer/artwork" / platform
        art.mkdir(parents=True)
        image = Image.new("RGB", (192, 256), color)
        ImageDraw.Draw(image).text((96, 128), label, fill="white", anchor="mm", font_size=62)
        image.save(art / "TSTP01.png")
        for suffix, _, payload in samples("TSTP01", platform):
            (folder / f"{label} [TSTP01].{suffix}").write_bytes(payload)
    subprocess.run([sys.executable, ROOT / "install.py", "--file-manager", manager, "--offline"],
                   cwd=ROOT, env=env, check=True, timeout=60)
    print("Expect blue Wii and red GC covers in Discs. Open the folder in icon view.", flush=True)
    return folder, env


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("manager", choices=desktop.MANAGERS)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prepare-only", action="store_true", help="create the offline test home without opening a GUI")
    mode.add_argument("--shell", action="store_true", help="open a private Bash session for manual diagnostics")
    args = parser.parse_args()
    commands = desktop.MANAGERS[args.manager].commands
    binary = next((path for name in commands if (path := shutil.which(name))), None)
    if not binary and not args.prepare_only:
        parser.error(f"Cannot find {commands[0]} on this PATH")
    try:
        folder, env = prepare(args.manager)
        if args.prepare_only:
            return 0
        if args.shell:
            env.update(PREVIEW_MANAGER=binary, PS1="(preview test) \\w \\$ ", HISTFILE="/dev/null")
            print('Run "$PREVIEW_MANAGER" "$HOME/Discs" to open the folder. Type exit when done.', flush=True)
            command = ["bash", "--noprofile", "--norc", "-i"]
        else:
            command = [binary, folder]
        return subprocess.run(["dbus-run-session", "--", *command], cwd=ROOT, env=env).returncode
    except subprocess.CalledProcessError:
        # Setup commands already report the reason on stderr.
        parser.exit(1, f"Desktop test stopped before opening {desktop.MANAGERS[args.manager].label}.\n")
    except (OSError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Desktop test stopped. {error}\n")


if __name__ == "__main__":
    sys.exit(main())
