# Automatic previews and competing thumbnailers

Start with [the installer](../README.md#install-for-your-account). For tests in a shared home use [the private desktop test](desktop-testing.md). No step requires removing ROM Properties, changing the system image or disabling a sandbox.

## Shared registration

The installer checks for `dolphin` or `dolphin6`, `thunar` or `Thunar`, `cosmic-files`, `nemo` and `nautilus` on PATH. It does not infer a file manager from your desktop session or scan other containers. A Flatpak or exported container wrapper alone gives no assurance of file or runtime access. Run installation in the environment that will execute the helper.

For example, to select only Dolphin and Thunar, keep ISO and skip online lookups, run this in the checkout.

```bash
python3 install.py --file-manager dolphin --file-manager thunar --offline
```

All five managers can discover the **same** file under `${XDG_DATA_HOME:-$HOME/.local/share}/thumbnailers/alt-rom-thumbnailer.thumbnailer`. Manager exclusions control installation targets, accepted temporary output formats and Tumbler's own switch. The shared protocol supplies no reliable caller ID. It cannot provide five independent visibility or privacy switches.

- `--no-thunar` disables this entry for modern Tumbler. Requests with its temporary filename are also declined. This affects other clients of the same Tumbler service.
- `--no-dolphin` removes the ordinary KIO PNG route. Uncheck the entry in Dolphin to keep it from selecting this provider.
- `--no-cosmic` removes the COSMIC temporary file route. COSMIC may still try the entry and fall through to a different helper.
- `--no-nautilus` and `--no-nemo` skip the named factory. Older Nemo and GNOME produce indistinguishable temporary files. With either enabled, the shared type can still be accepted from the other. Exclude both if neither should render. Use `--offline` or set `online = false` for a network restriction.

**A skipped manager may still see a descriptor installed for another manager.** On a sandboxed build it can take precedence over a working system provider and then fail. Use separate XDG environments when strict separation matters. Cached previews may still appear after exclusion or removal.

## Bubblewrap launch failures

When the installer reports **Bubblewrap could not start the user-local thumbnailer**, the desktop found the test entry but its sandbox could not execute the command. In the [Distrobox tests](compatibility.md#file-manager-support), both Nemo and Nautilus exposed the synthetic input and a temporary output directory to the sandbox. The launcher under the user's home was outside those mounts, so the helper never read a disc. Changing MIME types, raising the size limit or reinstalling Pillow cannot fix this launch failure.

The tested profiles also isolate the network and omit the artwork and cache directories. Moving just the executable into a system location would still leave those resources unavailable. Keep sandbox settings intact. Use a compatible manager for automatic previews or the [manual command](../README.md#use-from-a-terminal) for individual PNGs. For a mixed installation the installer continues with compatible targets. If every selected manager fails, it keeps the previous installation.

## Diagnose a conflict

Check a fresh local path with known custom artwork. Wrong or stale art can come from the file manager's own cache. The helper's `clear-cache` only clears its artwork database. Avoid clearing the whole desktop thumbnail cache.

```bash
python3 -m tools.check_mime --all --gio
python3 -m tools.check_mime --all-conflicts
```

The first command compares GIO MIME results for 22 synthetic samples with your registration. Omit `--gio` to prefer the KDE MIME finder. COSMIC uses its own resolver. If types are missing, see [optional MIME definitions](dolphin.md#optional-mime-registrations). The second command reads standard entries and Xfce service registrations, including duplicate basenames. It reports exact overlaps, without executing other providers or proving priority. Use `--no-generic-iso` to leave generic ISO types to other handlers.

**To set aside a competing user descriptor**, record its path, create a new backup folder outside every `thumbnailers` directory and move just that file there. This affects all its types across managers. Close and reopen the affected manager, or start a fresh test session. To undo, move the file back after checking that no replacement exists. Leave system files, default Open With actions, service menus and MIME XML alone. If a package controls a system provider, prefer its own settings.

## KDE Dolphin

Follow [Disable competing thumbnailers](dolphin.md#disable-competing-thumbnailers) for the exact checkboxes, including the separate ROM Properties file and directory plugins. Keep **Show Previews** enabled and adjust the local size limit. [KIO precedence](dolphin.md#how-kio-chooses-a-helper) can favor native plugins.

## Nautilus

**Stock GNOME on Linux usually cannot generate these previews.** [Nautilus](https://github.com/GNOME/nautilus/blob/46ddf262b21c963629d6f38396cac26a512cd4bd/src/nautilus-thumbnails.c#L701-L746) calls GNOME Desktop. Its [thumbnail sandbox](https://github.com/GNOME/gnome-desktop/blob/6a16e56d21f43ef3b996c6c59745805f24612dbe/libgnome-desktop/gnome-desktop-thumbnail-script.c#L676-L781) isolates the process from the home launcher, cache, artwork and network. A passing offline factory test is required even with `--file-manager nautilus`. If it fails, leave the sandbox in place. The [manual CLI](../README.md#use-from-a-terminal) still works from source.

On a compatible build, enable thumbnails for local files in **Files → Preferences** and use icon view. Inspect the following keys in that environment.

```bash
gsettings get org.gnome.nautilus.preferences show-image-thumbnails
gsettings get org.gnome.desktop.thumbnailers disable-all
gsettings get org.gnome.desktop.thumbnailers disable
```

**Competing thumbnailers.** GNOME Desktop checks [the user directory first](https://github.com/GNOME/gnome-desktop/blob/6a16e56d21f43ef3b996c6c59745805f24612dbe/libgnome-desktop/gnome-desktop-thumbnail.c#L291-L359). Set aside conflicting user entries as described above. GNOME's [disable settings](https://github.com/GNOME/gsettings-desktop-schemas/blob/f8a2714f5a0729ca8f4fc92248989058257fb071/schemas/org.gnome.desktop.thumbnailers.gschema.xml.in) affect every provider for a MIME type or every external thumbnailer. They cannot select one provider. Check a fresh test path after reopening Files. A previously cached preview does not demonstrate local generation.

## Nemo

In **Edit → Preferences → Preview**, set **Show thumbnails** to **Local Files Only**. Choose **16 GB** under **Only for files smaller than** for ordinary Wii and GameCube images. Check that the folder itself allows thumbnails. Record your old settings first. Raising this limit also allows other large local files to be previewed. Restore the old values after testing.

Nemo checks [file size before generation](https://github.com/linuxmint/nemo/blob/4aea5878ddc2ce4ce0e086980f080b14ed6f1111/libnemo-private/nemo-file.c#L4498-L4508). The [upstream default](https://github.com/linuxmint/nemo/blob/4aea5878ddc2ce4ce0e086980f080b14ed6f1111/libnemo-private/org.nemo.gschema.xml#L257-L272) is 1 MiB. A limit of zero blocks nonempty files. Inspect these settings from the same environment as Nemo.

```bash
gsettings get org.nemo.preferences show-image-thumbnails
gsettings get org.nemo.preferences thumbnail-limit
gsettings get org.cinnamon.desktop.thumbnailers disable-all
gsettings get org.cinnamon.desktop.thumbnailers disable
```

With `disable-all` true or your MIME type in `disable`, Cinnamon blocks **every external handler** for the affected types, including this one. These settings cannot select a provider.

**Competing thumbnailers.** Cinnamon searches the [user directory first](https://github.com/linuxmint/cinnamon-desktop/blob/7f9c45ef583baf881b2ddf8647dc9b3cf28d7936/libcinnamon-desktop/gnome-desktop-thumbnail.c#L225-L240) and keeps the [first handler for each MIME type](https://github.com/linuxmint/cinnamon-desktop/blob/7f9c45ef583baf881b2ddf8647dc9b3cf28d7936/libcinnamon-desktop/gnome-desktop-thumbnail.c#L484-L499). A system `rom-properties.thumbnailer` can usually stay in place. If two user files overlap, their order is unspecified. From the checkout, run `python3 -m tools.check_mime --all-conflicts`. Temporarily move only the competing **user** descriptor out of `${XDG_DATA_HOME:-$HOME/.local/share}/thumbnailers` into a fresh backup directory. This affects all its types and other file managers sharing that directory. Restart Nemo and try a fresh test path. Move the file back to undo, checking first that no replacement exists.

**Sandbox limit.** [Cinnamon Desktop 6.7.1](https://github.com/linuxmint/cinnamon-desktop/blob/7f9c45ef583baf881b2ddf8647dc9b3cf28d7936/debian/changelog#L101-L107) introduced optional [Bubblewrap isolation](https://github.com/linuxmint/cinnamon-desktop/blob/7f9c45ef583baf881b2ddf8647dc9b3cf28d7936/libcinnamon-desktop/gnome-desktop-thumbnail-script.c#L435-L535). When active, the process cannot reach the user-local launcher, home cache or network. A matching MIME type or working terminal preview cannot establish automatic support on that build. Leave the sandbox enabled.

## Thunar

In [**Edit → Preferences → Display**](https://docs.xfce.org/xfce/thunar/preferences), set **Show thumbnails** to **Local Files Only** and choose **Unlimited** under **Only show thumbnails for files smaller than**. Unlimited allows other large local files too. Record both settings so you can restore them. Thunar needs [Tumbler](https://docs.xfce.org/xfce/tumbler/start) with its **DesktopThumbnailer** plugin enabled on the same session bus. In a Distrobox, run this check in the same private session as Thunar.

```bash
gdbus call --session --dest org.freedesktop.thumbnails.Thumbnailer1 \
  --object-path /org/freedesktop/thumbnails/Thumbnailer1 \
  --method org.freedesktop.thumbnails.Thumbnailer1.GetSupported
```

Look for your disc's MIME type. This call can activate Tumbler and lists supported types across all providers. It cannot identify which one rendered a preview. Check for `Disabled=true`, `MaxFileSize`, `Locations` and `Excludes` under `[DesktopThumbnailer]` in `${XDG_CONFIG_HOME:-$HOME/.config}/tumbler/tumbler.rc` or the system default, typically `/etc/xdg/tumbler/tumbler.rc`. Keep that plugin enabled. The installer's `--no-thunar` sets [`Disabled=true` for this entry only](https://github.com/xfce-mirror/tumbler/blob/8adfce626d52df495f051c8598fa4fb3c7493152/plugins/desktop-thumbnailer/desktop-thumbnailer-provider.c#L130-L141) on Tumbler 4.18 and later when a shared descriptor remains.

**Competing thumbnailers.** Higher priorities run first. This installer leaves priority to Tumbler. Inspect `python3 -m tools.check_mime --all-conflicts` for ordinary entries. [ROM Properties can also install](https://github.com/GerbilSoft/rom-properties/blob/238f54b984ccf4128ee83c81f7a99be1a9b98a22/src/gtk/thumbnailer-dbus/CMakeLists.txt#L103-L133) a specialized provider named `com.gerbilsoft.rom-properties.SpecializedThumbnailer1.service` in a `thumbnailers` directory (Ubuntu packages can use `xfce4/thumbnailers`). Check both kinds before changing settings. For a conflicting built-in plugin, copy the system `tumbler.rc` into your user config only if absent. Back up any existing user config. Set `Disabled=true` under that specific plugin only. This affects every type that plugin handles.

1. For a competing system descriptor, copy the file with its original name into `${XDG_DATA_HOME:-$HOME/.local/share}/thumbnailers` **only if absent**. If a user copy exists, back it up outside that directory. Leave system files and `dbus-1/services` alone.
2. In the user copy, remove only overlapping MIME names from `MimeType=` for a [standard entry](https://github.com/xfce-mirror/tumbler/blob/8adfce626d52df495f051c8598fa4fb3c7493152/plugins/desktop-thumbnailer/desktop-thumbnailer-provider.c#L218-L238) or `MimeTypes=` for a [specialized service](https://github.com/xfce-mirror/tumbler/blob/8adfce626d52df495f051c8598fa4fb3c7493152/tumblerd/tumbler-manager.c#L1040-L1121). Keep at least one valid type. If all types overlap, keep the list intact. For a standard competitor you can lower its `Priority` under `[X-Tumbler Settings]` only when your DesktopThumbnailer priority is above [the minimum of zero](https://github.com/xfce-mirror/tumbler/blob/8adfce626d52df495f051c8598fa4fb3c7493152/tumbler/tumbler-thumbnailer.c#L67-L70). Ties have no guaranteed winner. A disabled copy can let the system entry load again. A standard user copy can also affect other file managers.
3. Restart the isolated D-Bus session or sign out and back in. Check a fresh test path. To undo, restore your backup or remove only the user copy you created, then start a fresh session. Retained overrides can mask future package changes.

## COSMIC Files

Use a Linux desktop build of `cosmic-files`, icon view and a fresh local directory. Non-desktop builds [skip external discovery](https://github.com/pop-os/cosmic-files/blob/667f8594689b98a51a05e02a57d624f8ad4c6380/src/thumbnailer.rs#L60-L174). Check the [MIME resolver](https://github.com/pop-os/cosmic-files/blob/667f8594689b98a51a05e02a57d624f8ad4c6380/src/mime_icon.rs#L65-L104) if a file works in GIO but fails here.

**Competing thumbnailers.** COSMIC checks the user directory before system directories and [tries handlers until it decodes a successful result](https://github.com/pop-os/cosmic-files/blob/667f8594689b98a51a05e02a57d624f8ad4c6380/src/item/thumbnail.rs#L286-L374). Directory order is unspecified. There is no per-provider switch or reliable same-name mask in this loader. Move a competing user descriptor out of the directory entirely. Merely changing its suffix can leave it discoverable. Use the provider's own controls for system entries where available. Fully restart Files after changes and test a fresh path because [failures can also be cached](https://github.com/pop-os/cosmic-files/blob/667f8594689b98a51a05e02a57d624f8ad4c6380/src/thumbnail_cacher.rs#L26-L87).
