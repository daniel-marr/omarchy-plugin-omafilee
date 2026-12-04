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
  `check-files.py` refuses anything that isn't a regular file. A file is
  converted where it is only when no part of its path is a link and no other
  user or group can change the folders leading to it or add anything to its
  own folder (a file directly in a sticky folder such as `/tmp` is therefore
  converted from a copy);
  otherwise its links are followed only where nobody but you or root could
  have made them (a link in a folder others can write to is refused), and
  it is opened once with no link followed, checked through that open handle,
  and copied from that handle into a private folder
  (`~/.cache/omafilee/staging/`, mode 700). The copy is what the converter
  reads, so a file, folder or link swapped in never reaches it. The
  converter writes a copy's results into that private folder too, and
  `check-files.py` then saves them beside the original: each is created
  new, which never follows a link or replaces a file, and is readable only
  by you from before any content is written, whatever the folder's
  defaults (a taken name gets " (2)"). Nothing is removed there; a result
  that can't be saved completely is reported.
  A file converted where it is has its results written by the converter.
  If the file is not readable by everyone, or has an access list (ACL), the
  converter runs with a umask that makes its results readable only by you;
  in a folder whose default access list would override that, the file is
  converted from a copy instead. Copied files are converted one folder at
  a time. Any one input refused stops the whole
  conversion.
- **Text shown in the plugin.** Everything from files, the converter and its
  catalogue is shown as plain text. The only links are the fixed websites of
  the optional tools.

OmaFilee runs inside the Omarchy shell with your user's permissions. It never
asks for administrator rights, installs packages or edits your configuration
files.
