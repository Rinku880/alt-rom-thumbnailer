# Test automatic previews on Bazzite and in Distrobox

Use the host for Dolphin and your existing boxes for the other file managers. Run the commands **inside the environment containing that file manager**, from the checkout on `develop`. Run one manager at a time. No real ROMs, downloads, keys or system MIME changes are needed.

To get the candidate in a fresh directory, run the following where the shared checkout should live.

```bash
git clone --branch develop https://github.com/Rinku880/alt-rom-thumbnailer.git alt-rom-preview-test
cd alt-rom-preview-test
```

## Protect the host installation

[Distrobox normally shares your home directory](https://distrobox.it/usage/distrobox-create/). Running the ordinary installer or uninstaller there can replace or remove the host's `~/.local/bin/alt-rom-thumbnailer`. Changing only `XDG_DATA_HOME` still shares that executable. An installation with identical paths looks like an upgrade even when the box has a different Python.

Use [the test runner](../tools/desktop_test.py) below. Each invocation makes a **new** `~/alt-rom-test-*` directory. Only its child processes get the test home, private XDG data, cache, state and configuration paths. The runner uses the default system data directories, a keyfile settings backend and a private D-Bus session. It preserves display access, the runtime directory and PATH. The box still has normal access to your host files. Do not copy personal files into the test home.

Requirements in each box include Python 3.11+ with Pillow available under `-I`, shared-mime-info (`update-mime-database`), `dbus-run-session`, the file manager and its [desktop dependencies](../README.md#requirements). GIO, GSettings and GDBus are useful diagnostics. Use an interpreter that runs inside the box. A host virtual environment can point to incompatible libraries. With an existing `uv` installation you can create a separate environment in a fresh directory inside the box.

```bash
test_runtime="$(mktemp -d "$HOME/alt-rom-runtime-XXXXXXXX")"
uv venv --managed-python --python 3.13 "$test_runtime/venv"
uv pip install --python "$test_runtime/venv/bin/python" --only-binary=:all: -r requirements.txt
source "$test_runtime/venv/bin/activate"
```

## Run one check

| Environment | Command from the checkout | What to check |
|---|---|---|
| Host KDE Dolphin | `python3 -m tools.desktop_test dolphin` | Enable the entry in Interface → Previews, then Show Previews. Check both colors. Repeat the [Dolphin regression checks](dolphin.md#desktop-acceptance-test) separately for your host installation. |
| Xfce box | `python3 -m tools.desktop_test thunar` | Tumbler and DesktopThumbnailer must be available on this session bus. Set local previews and Unlimited in [Display preferences](file-managers.md#thunar). |
| COSMIC box | `python3 -m tools.desktop_test cosmic` | Use a desktop build of COSMIC Files and icon view. Compare RVZ, ISO and GCZ. Report any [MIME or external handler differences](file-managers.md#cosmic-files). |
| Cinnamon box | `python3 -m tools.desktop_test nemo` | Record the native factory result first. On success, check [Nemo's preview preferences](file-managers.md#nemo) and raise its limit before judging full-sized games. |
| GNOME box | `python3 -m tools.desktop_test nautilus` | Expect the stock sandbox to block the probe. Record a skip as a limitation. Only a passing probe proceeds to Files. Enable local previews and check [GNOME settings](file-managers.md#nautilus). |

Each command installs the selected target offline in its test home, adds both fallback MIME files there and opens **Discs** with 22 synthetic samples. A failed factory test stops before launching the GUI. A missing library, missing D-Bus service or blocked container namespace needs to be recorded separately from a desktop rendering failure. Keep security settings enabled.

1. Choose icon view and a readable zoom level. **Wii samples should have a blue Wii cover and GameCube samples a red GC cover.** Both platforms use the same test game ID. Matching colors and labels help distinguish this helper from other providers.
2. Check both RVZ and ISO, then the remaining samples. Record missing formats and your [competing previewers](file-managers.md). A generic file icon, a stale cover or a successful manual command alone does not count as a desktop pass.
3. Close the test window. Repeat the command to get a new path and cache. Avoid killing processes from the host session. Never clear your entire thumbnail cache for a test.
4. After the synthetic check, verify local size limits with your own large files if desired. The test uses tiny prefixes and local art. It cannot verify network availability, a full-size file limit or a real disc dump.

## When the test stops before opening a window

A [Bubblewrap launch failure](file-managers.md#bubblewrap-launch-failures) means the selected manager cannot start the helper in its sandbox. Record that result for the tested build. An unknown cause means the desktop returned no preview without a recognized launch error. A timeout or unavailable library has its own message. No GUI result can be inferred from these failures.

## Inspect the test environment

Add `--prepare-only` for the offline setup without a GUI. Use `--shell` to open an interactive Bash shell on the private bus instead. For example, start with `python3 -m tools.desktop_test thunar --shell`. **Only run the following in the shell marked `(preview test)`**. Confirm that HOME matches the test directory printed by the runner.

```bash
echo "$HOME"
python3 -m tools.check_mime --all --gio
python3 -m tools.check_mime --all-conflicts
"$HOME/.local/bin/alt-rom-thumbnailer" identify "$HOME/Discs/Wii [TSTP01].rvz"
"$PREVIEW_MANAGER" "$HOME/Discs"
```

Use the relevant [settings or service diagnostics](file-managers.md) in this same shell. Omit `--gio` to prefer Qt for Dolphin. The Thunar service check can activate Tumbler, so run it after the installer has written the entry. To check removal, close the test window and run `python3 install.py --uninstall` in the private shell. Verify the managed executable and entry are gone and the synthetic art and MIME definitions remain. Type `exit` to end the shell.

The runner deliberately retains the printed test directory for inspection, including after a failed test. Once all test processes are closed, remove just that directory in your file manager. If you created the optional runtime, deactivate it and remove its exact directory after finishing all tests. Leave the host's actual `.local`, config and cache directories alone.

## Record the result

Include the tested commit, host or box distribution, manager and desktop library versions, probe result, MIME names, artwork seen for each console, preview size setting, any conflicting handlers, and whether a second fresh test succeeded. Record launch and isolation problems explicitly. [The compatibility matrix](compatibility.md) keeps automated evidence separate from desktop reports.
