# Dolphin integration and verification

Target the host Dolphin file manager, KDE Frameworks 6.17+ and regular files on local storage. The checks below distinguish a MIME registration problem from a parser, provider or previewer problem.

## How KIO chooses a helper

KIO discovers native plugins under `kf6/thumbcreator`, then finds unique `*.thumbnailer` files in the standard XDG data locations. The installer writes `$XDG_DATA_HOME/thumbnailers/alt-rom-thumbnailer.thumbnailer`, defaulting to `~/.local/share/thumbnailers`. The file supplies an absolute executable and the field codes `thumbnail %i %o %s`. KIO starts a process directly and reads its temporary PNG. No shell expansion, daemon, Qt build or environment-wide plugin path change is needed.

| KIO source | Consequence |
|---|---|
| [6.16 discovery](https://github.com/KDE/kio/blob/v6.16.0/src/gui/previewjob.cpp#L204-L225) | Older discovery removes collisions before checking enabled plugins. Disabling a native plugin can still leave the standard helper unavailable. |
| [6.17 selection](https://github.com/KDE/kio/blob/v6.17.0/src/gui/previewjob.cpp#L170-L218), [6.33 discovery](https://github.com/KDE/kio/blob/v6.33.0/src/gui/filepreviewjob.cpp#L749-L802) and [selection](https://github.com/KDE/kio/blob/v6.33.0/src/gui/previewjob.cpp#L227-L239) | First enabled handler for each MIME wins. Native plugins are enumerated first. There is no numeric priority knob in this descriptor. |
| [Exact type and ancestors](https://github.com/KDE/kio/blob/v6.33.0/src/gui/filepreviewjob.cpp#L225-L255) | Exact MIME wins, then ancestors, then a group wildcard. No chain of fallback helpers after execution. |
| [6.31 arguments](https://github.com/KDE/kio/blob/v6.31.0/src/gui/standardthumbnailjob.cpp) and [6.32 arguments](https://github.com/KDE/kio/blob/v6.32.0/src/gui/standardthumbnailjob.cpp) | Older code expands before splitting, so double quotes in filenames can disrupt arguments. Prefer 6.32+ for these filenames. Keep field codes unquoted. |
| [Dolphin preview settings](https://github.com/KDE/dolphin/blob/v26.12.0/src/settings/interface/previewssettingspage.cpp#L205-L228) | The visible label is derived from the first MIME type. The tooltip can reveal the actual descriptor path. |
| [Size checks](https://github.com/KDE/kio/blob/v6.33.0/src/gui/filepreviewjob.cpp#L325-L355) and [KIO cache](https://github.com/KDE/kio/blob/v6.33.0/src/gui/filepreviewjob.cpp#L709-L729) | The file size limit applies before header parsing. KIO may reuse an old preview after a configuration change. |

The file manager caches plugin discovery in memory. Fully exit Dolphin after installation, upgrades or removal. Rebuilding the application menu cache alone is insufficient.

## Existing conversion tools

A service menu can already use `application/x-rvz`. [ROM Properties](upstream-coverage.md) defines `application/x-rvz-image` and registers a native handler. The two names can coexist. An extension glob, magic priority and aliases all affect what [Qt resolves](https://doc.qt.io/qt-6/qmimedatabase.html#mimeTypeForFileNameAndData). Registering both names covers both outcomes. The installer leaves service menus, XML, default open actions and Dolphin settings untouched.

The same descriptor includes `application/x-nintendo-disc-container`, used by the conversion menu for GCM, GCZ, WIA, WBFS, CISO and WBI, along with the console-specific types and aliases. The MIME label can disagree with the actual platform. For example, a test database labeled a Wii CISO as GameCube. The helper uses the disc's binary signature to decide.

Run `python3 -m tools.check_mime` for RVZ alone or `python3 -m tools.check_mime --all` for both consoles and all filename variants. The command creates temporary synthetic files and compares their detected MIME types against your installed descriptor. It prefers a KDE MIME finder and otherwise reports GIO's answer. A match proves that the descriptor lists that MIME. Only the desktop check below establishes which plugin was selected.

- If Qt reports `application/x-rvz` and only this helper handles it, the ROM Properties previewer may stay enabled for other formats.
- If Qt reports `application/x-rvz-image`, disable the competing ROM Properties preview entry. Check for additional enabled standard thumbnailers handling the same type. A local file with a different basename does not override them by name.
- If the report says `requires --iso`, the desktop chose a generic disc image type. Rerun the installer with `--iso` only if you accept losing another previewer for unrelated disc images. This also covers generic compressed ISO types shared with PSP images. The helper rejects non-Nintendo files. The flag only changes registration.
- If the system reports `application/octet-stream`, confirm with Qt before changing MIME rules. Do not register a handler for all binary files.

### Optional MIME registrations

Skip the RVZ fallback when either RVZ name is already registered. [The sample XML](../contrib/alt-rom-thumbnailer-rvz.xml) supplies a standalone glob and magic rule without ROM Properties. With shared-mime-info installed, run the following from the checkout only on an unregistered machine.

```bash
mime="${XDG_DATA_HOME:-$HOME/.local/share}/mime"
mkdir -p "$mime/packages"
cp --no-clobber contrib/alt-rom-thumbnailer-rvz.xml "$mime/packages/"
update-mime-database "$mime"
python3 -m tools.check_mime
```

If GCM, RVM, GCZ, WIA, WBFS, CISO, WBI or WDF have no recognized type, the [disc image fallback](../contrib/alt-rom-thumbnailer-disc-images.xml) adds low-weight extension rules. It omits generic ISO files, PSP CSO and WBFS continuation parts. Existing higher-weight globs still win. You can install this independently of the RVZ fallback.

```bash
mime="${XDG_DATA_HOME:-$HOME/.local/share}/mime"
mkdir -p "$mime/packages"
cp --no-clobber contrib/alt-rom-thumbnailer-disc-images.xml "$mime/packages/"
update-mime-database "$mime"
python3 -m tools.check_mime --all
```

To remove a fallback, remove only the copy you added under `$mime/packages` and rerun `update-mime-database "$mime"`. The installer never creates or removes these XML files.

## Desktop acceptance test

Use a local disc you own and an empty directory for the two output PNGs. The online step discloses the six-character ID to GameTDB. Keep the helper offline if that is undesirable.

1. Record Dolphin, KIO, ROM Properties and Bazzite versions. Check the detected MIME. On an RPM-based host, `rpm -q dolphin kf6-kio-core rom-properties` can help, though package names can vary.
2. Run `~/.local/bin/alt-rom-thumbnailer identify "$disc"`. Check ID, disc index, platform and whether region was inferred. For a known Wii or GameCube ID with a cover, run the terminal preview commands in the [README](../README.md). To test GameTDB specifically, use an ID without local overrides or a previous cache entry. Verify both the online and offline images.
3. Enable the descriptor and folder previews in Dolphin. Set the local size allowance above the full disc size. Keep remote file previews disabled. KIO may copy an entire remote object locally before starting the helper.
4. Use a previously unpreviewed path for the first check. Verify the expected image in the folder. Test a new path offline with the same ID. Prefer a disposable test directory over clearing the global desktop cache or modifying game files. KIO caches by file URI and metadata, separately from the artwork database.
5. Check the conversion tool still appears, then uninstall and restart Dolphin. Verify that only the managed descriptor and launcher were removed. Repeat after a Bazzite image update before claiming update survival.

Record evidence for each console and container separately. A CLI preview, a GIO MIME match and successful discovery in Dolphin are separate results.
