#!/usr/bin/env python3
"""Fetches the helpers Filee bundles with every package (7-Zip and rhwp) into the engine's engines/ folder.

    fetch-bundled.py <engines.json> <runtime id> <download cache> <destination>

The URL, size and SHA-256 of each come from Filee's own engines.json at the pinned commit. An archive that does not
match, or that holds anything but plain files and folders, is refused. Standard library only.
"""

import hashlib
import json
import os
import shutil
import sys
import tarfile
import urllib.request

# name -> the executable Filee starts, and what else to keep beside it (licences and a note of the source).
BUNDLED = {
    "7zip": ("7zz", {"License.txt", "readme.txt"}),
    "rhwp": ("rhwp", {"LICENSE", "README.md", "SOURCE.txt"}),
}


def download(component, cache):
    path = os.path.join(cache, component["sha256"] + "." + component["kind"])
    if not os.path.exists(path):
        if not component["url"].startswith("https://"):
            raise SystemExit(f"refusing a download that is not HTTPS: {component['url']}")
        partial = path + ".partial"
        with urllib.request.urlopen(component["url"], timeout=120) as response, open(partial, "wb") as file:
            shutil.copyfileobj(response, file)
        os.replace(partial, path)
    digest = hashlib.sha256()
    with open(path, "rb") as file:
        for block in iter(lambda: file.read(1 << 20), b""):
            digest.update(block)
    if digest.hexdigest() != component["sha256"].lower() or os.path.getsize(path) != component["size"]:
        os.remove(path)
        raise SystemExit(f"checksum or size mismatch for {component['url']}")
    return path


def unpack(archive, name, destination):
    executable, keep = BUNDLED[name]
    target = os.path.join(destination, name)
    os.makedirs(target)
    found = False
    with tarfile.open(archive) as tar:
        for member in tar:
            base = os.path.basename(member.name)
            if base != executable and base not in keep:
                continue
            # Top level of the archive, or of its single folder; never a link.
            if not member.isfile() or member.name.count("/") > 1:
                continue
            with tar.extractfile(member) as source, open(os.path.join(target, base), "wb") as file:
                shutil.copyfileobj(source, file)
            if base == executable:
                os.chmod(os.path.join(target, base), 0o755)
                found = True
    if not found:
        raise SystemExit(f"{executable} was not found in {archive}")


def main():
    if len(sys.argv) != 5:
        raise SystemExit(__doc__)
    manifest_path, runtime, cache, destination = sys.argv[1:]
    with open(manifest_path, encoding="utf-8") as file:
        components = json.load(file)["platforms"][runtime]["components"]
    os.makedirs(cache, exist_ok=True)
    for name in BUNDLED:
        unpack(download(components[name], cache), name, destination)
        print(f"{name} {components[name]['version']} ready")


if __name__ == "__main__":
    main()
