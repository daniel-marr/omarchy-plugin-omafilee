# How OmaFilee works

OmaFilee is a shell plugin: everything a user sees is QML inside the Omarchy
shell. Every conversion is done by Filee's own command line, unmodified,
which the plugin sets up itself.

```
Omarchy shell (this repository)
  BarWidget.qml      bar button: click toggles the dial, right-click Formats
  pick-files.py      the desktop's file chooser, answering with file URIs
  check-files.py     refuses non-files; copies files others could swap
  Converter.qml      the dial, set-up, conversion, position, Hyprland rules
  FormatsWindow.qml  switches and order for what the ring shows
  FileeModel.js      catalogue, rings, switches, geometry, results (pure)
  EngineInstall.js   engine.lock.json, set-up steps and their checks (pure)
        |
        |  argument lists in, JSON out; started only to convert
        v
Converter: ~/.local/share/omafilee/engine-<id>-<sha>/
  filee-cli          Filee.Cli at the pinned commit (engine/filee.lock.json)
  engines/           7-Zip and rhwp, as Filee bundles them
  catalog.json       written at build time by engine/catalog
        |
        v
System tools when present: FFmpeg, LibreOffice, Ghostscript, Pandoc, calibre, Tesseract
```

## The converter

`engine/build.sh` checks out Filee at the full commit hash written in the
script itself and in `engine/filee.lock.json` (it refuses to build if the two
differ), publishes its command-line project self-contained for linux-x64 (no
desktop app, no debug symbols), adds the two helpers Filee bundles (7-Zip and
rhwp, pinned by SHA-256 in Filee's own `engines.json`), writes `catalog.json`,
and packs it as a `tar.zst` with fixed file order, owners and times. The bytes
still vary slightly between build machines and folders, so `engine.lock.json`
always names the exact archive the workflow published, and its build provenance
is attested. `engine/smoke.sh` converts one small file of each kind with the
result. The Engine workflow runs both on GitHub for a tag `engine-<id>`,
attaches build provenance and publishes the archive.

| | Filee's own Linux package | OmaFilee's converter |
| --- | --- | --- |
| Download | 139 MB | 67 MB |
| On disk | 296 MB | 201 MB |
| Start-up to list presets | 0.52 s | 0.38 s |

## The catalogue

`engine/catalog` is a small C# program that runs at build time only. It asks
Filee's classes for the formats, the conversion presets (interactive tools and
translation left out), Filee's default donuts, and for every preset the file
types it applies to and what each needs: nothing extra, or which optional
tools. Applicability follows Filee's own rules (`PresetAvailability` in its
desktop app, which the build leaves out), worked out from the converters
themselves rather than from what the build machine has installed.

The plugin draws everything from this file. The converter runs only for a
conversion (about 120 MB while it runs, then it exits) and for a quick check of
which optional tools are installed (about 86 MB for under half a second, when
the dial opens and every few seconds while Formats is open).

## Set-up

`engine.lock.json` names one archive per architecture: a URL under this
repository's releases, its exact size and its SHA-256. On the user's click the
plugin runs, as separate commands with argument lists: create its folder,
download with the size as a cap, compare size, compare SHA-256, list the
archive and refuse anything but plain files inside the one expected folder,
unpack to a staging folder, move it into place, and remove older converters.
The converter folder is named after the archive's SHA-256; the catalogue inside
it is the sign that set-up finished. A failure or cancel removes the partial
download and keeps any converter already in place.

## The ring

- **Switches** are kept in `~/.config/omafilee/formats.json` as differences
  from the defaults (`on`, `off`, and a dragged `order`), so a newer
  converter's defaults still arrive.
- **Defaults** are a short hand-made list per file type (`PICKS` in
  `FileeModel.js`), topped up from Filee's donuts, ten at most and only what
  works with the installed tools.
- **Order**: the list order is the ring order, from 12 o'clock clockwise.
  After the defaults, the rest are grouped by kind and sorted by name.
- **Faces**: up to ten slices show at once; past that, nine and **More**.

## The dial window

A floating, pinned xdg-toplevel titled `OmaFilee Dial`, so Hyprland's
Super+drag moves it. Rules are registered at runtime with `hyprctl eval`
(`hyprLua` in `Converter.qml`) and match only that title. Hyprland's own
animation is off for it; the dial fades and scales itself in and out.

When the dial closes, the plugin asks Hyprland where it is and saves that in
`~/.config/omafilee/position.json` as distances from the nearest corner of the
monitor's usable area. A named placement rule puts it there before it maps,
and every opening pulls it fully inside the usable area, so a saved position
can never leave it off-screen. A dial closed mostly off-screen keeps the
previous position. `FileeModel.pointFor` is the JavaScript reference for the
Lua placement and carries the tests.

## Tests

`tests/run` checks the JSON files and scripts and runs the Node unit tests:
the catalogue parser, availability, defaults, order, faces, set-up steps and
their checks, position and clamping, and that every text key exists. On an
Omarchy machine it also runs `omarchy plugin validate`. The converter build is
tested by `engine/smoke.sh`.

## Decisions

- **Filee's command line, not a host of our own.** A resident C# host was
  planned to hide .NET start-up; the build-time catalogue made it unnecessary,
  and the plugin talks only to Filee's documented command line.
- **Nothing installed for the user.** Optional tools stay the user's choice;
  conversions that need them are shown inactive, with a link.
- **One-drop conversions only.** Filee's interactive tools (crop, annotate,
  PDF page editor, video clip and so on) need editing windows and are left
  out, as are watch folders, history and preset editing.
