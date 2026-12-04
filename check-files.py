#!/usr/bin/python3
"""Checks the files OmaFilee is about to convert, and binds each one to the
file the user chose.

    check-files.py <staging folder> <path>...

For each path:

- It must be a regular file (or a link to one). A folder, or anything else,
  is refused, whatever its name.
- If no other user can change the way to it (no part of the path is a link,
  every folder on it is owned by this user or root and writable by nobody
  else, and in a sticky folder such as /tmp the entry is this user's), it is
  converted where it is: nobody else can swap it between this check and the
  conversion.
- Otherwise it is opened, checked to be a regular file through that open
  handle, and copied into a private staging folder; the copy is what gets
  converted. A file swapped after that can't reach the converter.

Prints one JSON document:

    {"files": [{"path": <as given>, "use": <path to convert>, "ok": bool}],
     "staged": bool, "stagingFailed": bool}

"stagingFailed" is true when a file was fine but the private copy couldn't be
made (a full or unwritable cache), so the dial can say so.

Exit codes: 0 checked (see "ok"), 2 wrong arguments. Started by
Converter.qml with python3 -I. Standard library only.
"""

import json
import os
import stat
import sys

COPY_CHUNK = 1 << 20


def only_trusted_can_change(directory, entry, uid):
    """Whether only this user or root can replace `entry` inside `directory`."""
    st = os.stat(directory)
    if st.st_uid not in (uid, 0):
        return False
    mode = st.st_mode
    # Group write counts as shared: a group's members can't all be listed
    # reliably (some belong through their primary group only).
    if not mode & (stat.S_IWOTH | stat.S_IWGRP):
        return True
    # A sticky folder (/tmp): others can add entries but not replace someone else's.
    if mode & stat.S_ISVTX:
        try:
            return os.lstat(os.path.join(directory, entry)).st_uid in (uid, 0)
        except OSError:
            return False
    return False


def stays_put(path, uid, top="/"):
    """Nobody but this user or root can change what `path` names: no part of
    it is a link (a link's target could lie anywhere, through further links),
    and every folder from / down can only be changed by this user or root.
    (`top` is where the walk starts, for the tests.)"""
    if not path.startswith(top.rstrip("/") + "/"):
        return False
    parts = [part for part in path[len(top.rstrip("/")):].split("/") if part]
    if any(part in (".", "..") for part in parts):
        return False
    directory = top
    for part in parts:
        if not only_trusted_can_change(directory, part, uid):
            return False
        directory = os.path.join(directory, part)
        if stat.S_ISLNK(os.lstat(directory).st_mode):
            return False
    return True


class StagingError(Exception):
    """The input was fine; the private copy couldn't be written."""


def copy_into(fd, target):
    """Copies from `fd` to a new `target`. Reading fails with OSError (the
    input); creating, writing or closing the copy with StagingError."""
    try:
        out = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    except OSError as error:
        raise StagingError(error)
    try:
        while True:
            chunk = os.read(fd, COPY_CHUNK)
            if not chunk:
                break
            try:
                while chunk:
                    chunk = chunk[os.write(out, chunk):]
            except OSError as error:
                raise StagingError(error)
        try:
            os.fsync(out)
        except OSError as error:
            raise StagingError(error)
    except BaseException:
        os.close(out)
        os.unlink(target)
        raise
    try:
        os.close(out)
    except OSError as error:
        os.unlink(target)
        raise StagingError(error)


def stage(path, staging, index):
    """Copies the regular file `path` names, through one open handle, into
    `staging`. None if it isn't one; StagingError if the copy can't be made."""
    fd = os.open(path, os.O_RDONLY | os.O_NOCTTY)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        try:
            if not os.path.isdir(staging):
                os.makedirs(staging, 0o700)
            folder = os.path.join(staging, str(index))
            os.mkdir(folder, 0o700)
            target = os.path.join(folder, os.path.basename(path))
        except OSError as error:
            raise StagingError(error)
        copy_into(fd, target)
        return target
    finally:
        os.close(fd)


def check(staging, paths, uid, top="/"):
    files = []
    staged = False
    staging_failed = False
    for index, path in enumerate(paths):
        entry = {"path": path, "use": path, "ok": False}
        files.append(entry)
        try:
            if not path.startswith("/") or not stat.S_ISREG(os.stat(path).st_mode):
                continue
            if stays_put(path, uid, top):
                entry["ok"] = True
                continue
            staged = True
            copy = stage(path, staging, index)
            if copy:
                entry["use"] = copy
                entry["ok"] = True
        except StagingError:
            staging_failed = True
        except OSError:
            continue
    return {"files": files, "staged": staged, "stagingFailed": staging_failed}


def main():
    if len(sys.argv) < 3 or not sys.argv[1].startswith("/"):
        print("usage: check-files.py <staging folder> <path>...", file=sys.stderr)
        return 2
    result = check(sys.argv[1], [os.fsdecode(arg) for arg in sys.argv[2:]], os.getuid())
    json.dump(result, sys.stdout, ensure_ascii=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
