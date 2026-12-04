# OmaFilee

Drag, drop, converted, on Omarchy. Drop files on the dial, pick a format from
the ring around them, and the converted files land next to the originals.
Images, PDFs, office documents, e-books, video, audio, archives, fonts and
more: every conversion [Filee](https://github.com/KnifeLemon/Filee) can do, in
the Omarchy theme. Everything runs offline on your machine.

![The OmaFilee dial with a photo loaded, beside the Formats window](preview.png)

> **Unofficial.** OmaFilee is a community plugin built on Filee's conversion
> engine. It is not made or supported by the Filee project; report problems
> here. See [NOTICE.md](NOTICE.md) for credits.

## Install

```bash
omarchy plugin add https://github.com/daniel-marr/omarchy-plugin-omafilee --enable
```

This adds a swap-arrows button to the right of your bar. Click it, then click
**Set up** in the middle of the dial. That downloads the converter (about
67 MB, once) and you're done: there is nothing else to install.

Move the button with
`omarchy bar move daniel-marr.omafilee --section <section>`.

### Requirements

- **Omarchy 4** with shell plugins, on a 64-bit Intel or AMD processor. Tested
  on Omarchy 4.5.0 with Hyprland 0.56.2, on one laptop screen at 125% scale.
  There is no ARM64 converter yet.
- About 200 MB of disk space for the converter.
- `curl`, `tar` and `zstd`, which Omarchy already has.

## Use

| Action | What happens |
| --- | --- |
| Click the bar button | Opens the dial where you last left it (top-right, under the bar, at first). Click again to close it; nothing else closes it. |
| Drop files on the middle | The conversions for that file type fan out around the ring. |
| Click a slice | Converts the files. An arc round the ring shows how far along it is. |
| Drop files straight onto a slice | Converts in one go. |
| Click **More**, or turn the mouse wheel | Turns the ring to its next face when there are more than ten conversions. Holding dragged files over **More** does the same. |
| Click the empty middle | Opens a file picker instead of dragging. |
| Click the middle while files are loaded | Clears them. Right-click always clears. |
| Click the middle while converting | Cancels. |
| Click the middle when done | Opens the file picker for the next files. Converted files are saved next to the originals. |
| Right-click the bar button | Opens or closes **Formats**: the switches for what the ring shows. |
| **Super + drag** | Moves the dial, like any window. It opens there next time, always fully on screen; **Reset dial position** at the bottom of Formats puts it back top-right. |

The dial follows you across workspaces and stays above other windows
(fullscreen apps still cover it). Files that fail stay loaded, so you can try
another slice; the reason shows in the middle.

### Choosing what the ring shows

**Formats** has one list per file type (images, PDF, documents, video and so
on) with a switch beside every conversion Filee can do for it. What is
switched on is what the ring shows, **in list order**: the first one at
12 o'clock, then clockwise. Drag a row by its handle to move it. Past ten,
the ring shows the first nine and **More**.

Out of the box each type has its ten most common conversions switched on, so
the ring fits on one face; the rest of the list is grouped by kind (rotate and
flip together, pages per sheet together, and so on). While Formats is open
the dial previews the type you selected, so every switch and every move shows
on the ring straight away. **Reset** brings a type back to its defaults.

The ring only shows conversions that can apply to the files you dropped.

### Inactive conversions

Most conversions work with nothing but the converter. A few need other
software on your computer, which OmaFilee uses when it is there but never
installs. Until it is there those conversions are inactive: listed last in
Formats, faded, off unless you switch them on, each naming what it needs with
a link to its website. Once the software is installed they move up into the
active list by themselves.

| Software | What it adds | On Omarchy |
| --- | --- | --- |
| FFmpeg | All video and audio | Installed by default |
| LibreOffice | Older and open office files: DOC, RTF, ODT, WordPerfect, Pages, Keynote, Numbers; Visio and CorelDRAW drawings | Installed by default |
| Tesseract | Text recognition for searchable PDFs | Installed by default |
| Ghostscript | Print and design files: EPS and PostScript | Usually present, as a dependency |
| Pandoc | Writers' and developers' markup: LaTeX, AsciiDoc, Org, reStructuredText, Jupyter, DocBook | Not installed |
| calibre | Kindle and rare e-books: MOBI, AZW3, LIT, LRF | Not installed |
| ExifTool | Photo and video metadata | Not installed |

Install any of them from Arch's packages, as you would anything else; their
names are `ffmpeg`, `libreoffice-fresh`, `tesseract`, `ghostscript`,
`pandoc-cli`, `calibre` and `perl-image-exiftool`. Formats notices within a
few seconds; an open dial, the next time it opens.

### Scripting

Toggle the dial, or open it with files loaded and optionally convert straight
away with a preset id:

```bash
omarchy-shell shell toggle daniel-marr.omafilee ''
omarchy-shell shell summon daniel-marr.omafilee '{"files":["/abs/a.heic","/abs/b.png"],"preset":"to-jpg","convert":true}'
omarchy-shell shell summon daniel-marr.omafilee '{"formats":true}'
omarchy-shell shell summon daniel-marr.omafilee '{"setup":true}'
omarchy-shell shell summon daniel-marr.omafilee '{"position":"reset"}'
omarchy-shell shell summon daniel-marr.omafilee '{"pick":true}'
omarchy-shell shell summon daniel-marr.omafilee '{"cancel":true}'
```

Paths must be absolute; at most 200 files per call. Preset ids are the `id`
fields under `presets` in the converter's `catalog.json` (see below for where
it lives). `{"setup":true}` starts set-up, as a click on **Set up** does;
`{"position":"reset"}` does what **Reset dial position** does, and
`{"pick":true}` opens the file picker, for a keybind that goes straight to
choosing files; `{"cancel":true}` cancels a conversion, as a click on the
middle does.

## What it changes on your system

- **The converter**, in `~/.local/share/omafilee/`. It is downloaded only when
  you click **Set up** (or send `{"setup":true}`), from this repository's
  GitHub releases, over HTTPS. The plugin accepts exactly one archive: the one
  whose address, size and SHA-256 are written in
  [`engine.lock.json`](engine.lock.json). Anything else is deleted without
  being unpacked. The plugin makes no other network requests.
- **Settings**, in `~/.config/omafilee/`: your format switches and their
  order (`formats.json`), where you left the dial (`position.json`), and the
  converter's own settings and logs (`filee/`). A Filee you installed yourself
  is not touched and not used.
- **Converted files** are written next to the originals. Existing files are
  kept (the new one gets a number). Nothing is uploaded.
- **Hyprland rules, at runtime only.** When the shell loads the plugin, it runs
  `hyprctl eval` to register rules that match only its own dial window
  (class `org.quickshell`, title `OmaFilee Dial`): float, pin, no border,
  shadow or blur, no Hyprland animation (the dial draws its own), no
  Omarchy titlebar (4.6 and later; the Formats window opts out too and has
  its own close button), don't take
  focus when opening, place it where you last left
  it (top-right under the bar at first), always fully on screen, and raise
  above other windows when focus changes. They're registered again after
  a Hyprland config reload. Your Hyprland config files are not edited.
- **Commands it runs:** the converter (`filee-cli`, in a session of its own
  through `setsid`), `pick-files.py` with `python3` (the desktop's file
  chooser, as `omarchy-file-select` uses, answering with file URIs so every
  file name arrives intact), `check-files.py` with `python3` (checks that each
  input is a file, following only links nobody else could have made; one in
  a folder other users can write to is first copied to a private folder in
  `~/.cache/omafilee/staging/`, converted there, and the result copied next
  to the original as a new file with no more permissions than the original,
  so nobody can swap the file in between or redirect the result),
  `rm` (removes those copies afterwards),
  `hyprctl eval` (the rules above), `hyprctl -j clients` and `hyprctl -j
  monitors` (to note where the dial was when it closes), and for set-up
  `curl`, `sha256sum`, `tar`, `stat`, `mkdir`, `mv`, `rm` and `find`, all
  confined to `~/.local/share/omafilee/`. The optional tools' links open in
  your browser. File names are passed as arguments, never through a shell.

## Update

```bash
omarchy plugin update daniel-marr.omafilee
```

An update that needs a newer converter shows **Set up** again; one click
fetches it, and your switches, order and dial position are kept.

### From 0.1.0

- OmaFilee no longer uses a Filee you installed: it brings its own converter.
  If nothing else needs it, remove Filee with the `uninstall.sh` in
  `~/.local/share/filee/application/`.
- 0.1.0 read the donuts you had arranged in the Filee app
  (`~/.config/Filee/profiles.json`). 1.0 has its own **Formats** lists and
  doesn't read that file; arrange them once in Formats.
- The rules 0.1.0 gave Hyprland match a window title 1.0 no longer uses, so
  they do nothing; `hyprctl reload` clears them if you like.

## Remove

```bash
omarchy plugin remove daniel-marr.omafilee
hyprctl reload    # drops the window rules straight away
```

Then delete `~/.local/share/omafilee` (the converter) and, if you don't want
your switches kept, `~/.config/omafilee`.

## Troubleshooting

- **"Set-up failed · Download failed":** check your connection and click the
  middle to try again. Nothing is left half-installed.
- **"Not for this CPU":** there is no converter for ARM64 yet.
- **"Rename file and try again."** when the name contains `*` or `?`: the
  converter treats those characters as wildcards, which could pick up other
  files in the same folder, so OmaFilee refuses those names.
- **A slice is faded ("Inactive · needs ..."):** it needs software that isn't
  installed (see Inactive conversions).
- **The dial opens as a tiled window:** the runtime rules didn't register.
  `hyprctl repl 'return tostring(_G.omafilee_rules)'` should print
  `omafilee-6`; check the shell log with
  `quickshell log -p /usr/share/omarchy/shell | grep omafilee`.

## How the converter is built

The converter is Filee's command line, built from Filee's source at the commit
pinned in [`engine/filee.lock.json`](engine/filee.lock.json), without Filee's
desktop app. [`engine/build.sh`](engine/build.sh) does the build;
the [Engine workflow](.github/workflows/engine.yml) runs it on GitHub when an
`engine-<id>` tag is pushed, checks that it converts
([`engine/smoke.sh`](engine/smoke.sh)), attaches build provenance and
publishes the archive as the release of that tag. Its size and SHA-256 are
then committed to `engine.lock.json`, so every version of the plugin names the
one archive it will accept. Verify a downloaded archive's provenance with
`gh attestation verify <archive> --repo daniel-marr/omarchy-plugin-omafilee`.

Each archive also carries `catalog.json`, written at build time from Filee's
own classes: the formats, the presets, Filee's default donuts, and for every
conversion the file types it applies to and which optional tools that needs.
The plugin draws the ring from that file and starts the converter only to
convert; nothing of it runs in the background. More in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Development

```bash
./tests/run                  # JSON, scripts, unit tests and (on Omarchy) plugin validation
./scripts/dev-install.sh     # copy this checkout into ~/.config/omarchy/plugins and enable it
omarchy restart shell        # the running shell keeps the old code until restarted
```

To work on the converter build (needs the .NET SDK named in
`engine/filee.lock.json`):

```bash
./engine/build.sh /tmp/omafilee-engine           # prints the archive's size and SHA-256
node scripts/dev-engine.mjs /tmp/omafilee-engine/omafilee-engine-*.tar.zst
```

`dev-engine.mjs` runs the plugin's own set-up steps on an archive you built,
so it only accepts one that matches `engine.lock.json`.

| File | What it holds |
| --- | --- |
| `FileeModel.js` | Pure logic: the catalogue, rings and switches, hit testing, reading the converter's output |
| `EngineInstall.js` | Pure logic for set-up: the lock file, each command and its check |
| `Converter.qml` | The dial window, set-up and conversion |
| `FormatsWindow.qml` | The format switches |
| `BarWidget.qml` | The bar button |
| `i18n/en.json` | Every piece of text the plugin shows |
| `engine/` | The converter build, the catalogue writer and the smoke test |
| `engine.lock.json` | The one converter archive this version accepts |

## Support and security

Report problems and ask questions in
[issues](https://github.com/daniel-marr/omarchy-plugin-omafilee/issues).
Report security problems privately, as [SECURITY.md](SECURITY.md) describes.
See [CHANGELOG.md](CHANGELOG.md) for what changed in each version.

## License

MIT, see [LICENSE](LICENSE). Filee is MIT-licensed by Myeonggu Kim (KnifeLemon)
and the Filee contributors; see [NOTICE.md](NOTICE.md).
