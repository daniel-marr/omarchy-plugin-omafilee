# Changelog

## 1.0.0

OmaFilee now brings its own converter and is set up with one click.

- **Only the files you chose.** A file in a folder other users can write to
  is copied to a private folder before converting, so it can't be swapped
  for something else (such as a folder) in between; the result is still
  saved next to the original. A link someone else could have made (one in
  such a folder) is never followed, and a result never replaces or writes
  through an existing file, nor gets more permissions than the original.
- **One-click set-up.** Click **Set up** in the dial once: it downloads a build
  of Filee's converter (about 67 MB) from this repository's releases and
  checks it against the size and SHA-256 written in `engine.lock.json`. A
  separate Filee install, Python and the terminal are no longer needed.
- **Every Filee conversion.** All of Filee's conversions can be put on the ring,
  each offered only for the file types it applies to, following Filee's own
  rules. Conversions that need software that isn't installed (Pandoc, calibre
  and so on) are marked inactive and link to it; OmaFilee never installs
  anything.
- **Formats.** Right-click the bar button: one list per file type, a switch for
  every conversion and a handle to put them in order. The list order is the
  ring order, starting at 12 o'clock. Each type starts with its ten most common
  conversions. The dial previews the selected type while Formats is open.
- **More than ten.** Past ten, the ring shows nine and **More**, which turns to
  the next face (as does the mouse wheel).
- **Progress.** The arc round the ring fills as the conversion runs.
- **The dial remembers where you put it**, measured from the nearest corner,
  and always opens fully on screen. **Reset dial position** in Formats puts it
  back top-right.
- **Its own animation:** it grows in where it opens and shrinks away where it
  closes.
- **The middle always picks.** With no files loaded, a click on the middle
  opens the file picker, also right after a conversion; the type of the files
  loaded ("PDF", "PNG × 3") shows there instead of their names.
- **Removed:** opening the output folder from the middle (converted files are
  saved next to the originals); reading the Filee app's arranged donuts
  (`~/.config/Filee/profiles.json`); the "Caption" slice, which Filee supports
  on Windows only.
- **Omarchy 4.6 titlebars:** the dial and Formats opt out of the titlebar
  Omarchy 4.6 gives floating windows (its minimize, maximize and tile buttons
  don't suit them); Formats has its own close button. If Hyprland closes the
  dial (Super + W), OmaFilee notices, so the bar button stays in step.
- **Files are what you chose:** a dropped link to a file on another computer
  is refused rather than read as a local path, file names are kept exactly
  (no trimmed spaces), and a folder named like a file (`photos.png`) is
  never sent to the converter. Files picked in the chooser come back as
  URIs (`pick-files.py`), so a name containing a newline is still one file.
- **Cancel stops everything:** the converter runs in its own session and is
  cancelled the way Filee cancels (it stops FFmpeg, LibreOffice and the like,
  and removes half-written output); anything still running after five
  seconds is stopped too.
- The dial window is now titled `OmaFilee Dial`, so rules left by 0.1.0 no
  longer apply to it.

Converter: Filee 2.5.0 (commit `aee96c3d04f452ccbd5ba4192f579b08c34d9e20`),
linux-x64.

## 0.1.0

First release: Filee's donut in the Omarchy theme, using a separately
installed Filee command line.
