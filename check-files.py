#!/usr/bin/python3
"""Checks the files OmaFilee is about to convert, and binds each one to the
file the user chose.

    check-files.py <staging folder> <path>...

For each path:

- It must be a regular file (or a link to one). A folder, or anything else,
  is refused, whatever its name.
- If no other user can change the way to it (every folder on the path, and on
  the path a link points into, is owned by this user or root, is not writable
  by anyone else, and in a sticky folder such as /tmp the entry is this
  user's), it is converted where it is: nobody else can swap it between this
  check and the conversion.
- Otherwise it is opened, checked to be a regular file through that open
  handle, and copied into a private staging folder; the copy is what gets
  converted. A file swapped after that can't reach the converter.

Prints one JSON document:

    {"files": [{"path": <as given>, "use": <path to convert>, "ok": bool}],
     "staged": bool}

Exit codes: 0 checked (see "ok"), 2 wrong arguments. Started by
Converter.qml with python3 -I. Standard library only.
"""

import grp
import json
import os
import shutil
import stat
import sys

COPY_CHUNK = 1 << 20


def is_private_group(gid, uid):
    """The user's own group, with nobody else in it (as useradd makes on Arch)."""
    try:
        group = grp.getgrgid(gid)
    except KeyError:
        return False
    return gid == os.getgid() and not [member for member in group.gr_mem if member != user_name(uid)]


def user_name(uid):
    try:
        import pwd
        return pwd.getpwuid(uid).pw_name
    except KeyError:
        return ""


def only_trusted_can_change(directory, entry, uid):
    """Whether only this user or root can replace `entry` inside `directory`."""
    st = os.stat(directory)
    if st.st_uid not in (uid, 0):
        return False
    mode = st.st_mode
    others_write = bool(mode & stat.S_IWOTH)
    group_write = bool(mode & stat.S_IWGRP) and not is_private_group(st.st_gid, uid)
    if not (others_write or group_write):
        return True
    # A sticky folder (/tmp): others can add entries but not replace someone else's.
    if mode & stat.S_ISVTX:
        try:
            return os.lstat(os.path.join(directory, entry)).st_uid in (uid, 0)
        except OSError:
            return False
    return False


def chain_is_trusted(path, uid):
    """Every folder from / down to `path`'s own entry can only be changed by this user or root."""
    parts = [part for part in path.split("/") if part]
    directory = "/"
    for part in parts:
        if not only_trusted_can_change(directory, part, uid):
            return False
        directory = os.path.join(directory, part)
    return True


def stays_put(path, uid):
    """Nobody but this user or root can change what `path` names."""
    absolute = os.path.abspath(path)
    real = os.path.realpath(absolute)
    return chain_is_trusted(absolute, uid) and chain_is_trusted(real, uid)


def stage(path, staging, index):
    """Copies the regular file `path` names, through one open handle, into `staging`."""
    fd = os.open(path, os.O_RDONLY | os.O_NOCTTY)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        folder = os.path.join(staging, str(index))
        os.mkdir(folder, 0o700)
        target = os.path.join(folder, os.path.basename(path))
        out = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(fd, "rb", closefd=False) as source, os.fdopen(out, "wb") as copy:
                shutil.copyfileobj(source, copy, COPY_CHUNK)
        except BaseException:
            os.unlink(target)
            raise
        return target
    finally:
        os.close(fd)


def check(staging, paths, uid):
    files = []
    staged = False
    for index, path in enumerate(paths):
        entry = {"path": path, "use": path, "ok": False}
        files.append(entry)
        try:
            if not path.startswith("/") or not stat.S_ISREG(os.stat(path).st_mode):
                continue
            if stays_put(path, uid):
                entry["ok"] = True
                continue
            if not staged:
                os.makedirs(staging, 0o700, exist_ok=False)
                staged = True
            copy = stage(path, staging, index)
            if copy:
                entry["use"] = copy
                entry["ok"] = True
        except OSError:
            continue
    return {"files": files, "staged": staged}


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
