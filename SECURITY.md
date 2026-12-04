# Security

Please report security problems privately: on this repository's **Security**
tab, choose **Report a vulnerability**. Don't open a public issue for them.

Useful things to include: the OmaFilee version (`manifest.json`), the
converter in use (the folder name under `~/.local/share/omafilee/`), and the
steps that show the problem.

## What OmaFilee trusts

- **The converter download.** Set-up accepts exactly one archive per plugin
  version: the one whose URL (this repository's releases only), byte size and
  SHA-256 are written in `engine.lock.json`. The download is capped at that
  size, checked, and its listing inspected before anything is unpacked: only
  plain files and folders inside the one expected folder are accepted.
- **The converter build.** It is Filee's unmodified source at the commit pinned
  in `engine/filee.lock.json`, built by `.github/workflows/engine.yml` with
  pinned actions and SDK, and published with build provenance. Verify an
  archive with
  `gh attestation verify <archive> --repo daniel-marr/omarchy-plugin-omafilee`.
- **Files you drop.** Their paths are passed to the converter as arguments,
  never through a shell. Names containing `*` or `?` are refused, because
  Filee's command line would treat them as wildcards. Before converting,
  `check-files.py` opens each path one part at a time from `/`, never
  letting the system follow a link on its own. A link is followed only when
  nobody but you or root could have made it (its folder is yours or root's
  and no other user or group can write to it; in a sticky folder such as
  `/tmp`, the link must be yours). A link in a folder others can write to is
  refused, since whoever made it could point it at any file of yours. What is
  opened must be a regular file, checked through the open handle; anything
  else is refused, whatever its name.
  A file is converted where it is only when it was reached without links and
  no other user or group can change the folders leading to it. Otherwise it
  is copied, from the handle that was checked, into a private folder
  (`~/.cache/omafilee/staging/`, mode 700); the copy is what the converter
  reads, so a file swapped in afterwards never reaches it. Its results are
  written to that private folder too, then copied into the original's folder
  by `check-files.py`: the folder the file was chosen in, as recorded by the
  same walk that opened the file. It is opened the same way again and must
  still be that folder. Each result file is written without a name and
  named only once complete; an existing file or link with its name is
  never replaced or written through (the result gets " (2)"). A result
  never gets more permissions than its input had. A result folder is
  written only if it is still the new, empty folder just made; if it can't
  be copied completely, only what this run made in it is removed (each
  entry checked to be the one created), never anything else. Copied files are converted one folder at a time. Any one input refused
  stops the whole conversion.
- **Text shown in the plugin.** Everything from files, the converter and its
  catalogue is shown as plain text. The only links are the fixed websites of
  the optional tools.

OmaFilee runs inside the Omarchy shell with your user's permissions. It never
asks for administrator rights, installs packages or edits your configuration
files.
