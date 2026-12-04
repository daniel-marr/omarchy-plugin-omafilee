#!/usr/bin/python3
"""Checks the files OmaFilee is about to convert, and binds each one to the
file the user chose.

    check-files.py <staging folder> <path>...

For each path:

- If no other user can change the way to it (no part of the path is a link,
  every folder on it is owned by this user or root and writable by nobody
  else, and in a sticky folder such as /tmp the entry is this user's), it is
  converted where it is, if it is a regular file: nobody else can swap it
  between this check and the conversion.
- Otherwise its links are followed here, and only those nobody but this
  user or root could have made (see resolve); a link in a folder others can
  write to is refused, since whoever made it could point it at any file of
  this user's. The result is opened once, with no link followed anywhere in
  it, checked to be a regular file through that open handle, and copied
  from that handle into a private staging folder. The copy is what gets
  converted: exactly the file that was checked.
- A folder, or anything else that isn't a regular file, is refused,
  whatever its name.

Prints one JSON document:

    {"files": [{"path": <as given>, "use": <path to convert>, "ok": bool}],
     "staged": bool, "stagingFailed": bool, "umask": <octal string>}

"umask" is what the converter must run with: this process's, plus no access
for group or others wherever one of the inputs doesn't let them read it. A
result is then never more readable than the file it came from. Mode bits
don't tell the whole story where access lists (ACLs) are used, so:

- An input with an access list counts as private: its group bits are only
  the list's mask, not what any one account may do.
- A folder with a default access list gives new files that list whatever the
  umask says. A file that isn't readable by everyone is refused there
  ("why": "acl" in its entry) rather than converted into something more
  accounts can read.

"stagingFailed" is true when a file was fine but the private copy couldn't be
made (a full or unwritable cache), so the dial can say so.

Exit codes: 0 checked (see "ok"), 2 wrong arguments. Started by
Converter.qml with python3 -I. Standard library only.
"""

import errno
import json
import os
import stat
import sys

COPY_CHUNK = 1 << 20
MAX_LINKS = 40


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


def resolve(path, uid, top="/"):
    """`path` with its links followed, but only links nobody but this user
    or root could have made or changed. None if someone else's link is in
    the way, or the path has "." or ".." in it. What it returns is only a
    name: open_file then refuses it if a link appears in it after all."""
    top = top.rstrip("/")
    parts = [part for part in path[len(top):].split("/") if part]
    if not path.startswith(top + "/") or any(part in (".", "..") for part in parts):
        return None
    for _ in range(MAX_LINKS):
        directory = top or "/"
        for i, part in enumerate(parts):
            entry = os.path.join(directory, part)
            if stat.S_ISLNK(os.lstat(entry).st_mode):
                if not only_trusted_can_change(directory, part, uid):
                    return None
                # Everything before the link has no link in it, so ".." in
                # the target can be taken as written.
                target = os.path.normpath(os.path.join(directory, os.readlink(entry)))
                if not target.startswith(top + "/"):
                    return None
                parts = [p for p in target[len(top):].split("/") if p] + parts[i + 1:]
                break
            directory = entry
        else:
            return os.path.join(top or "/", *parts)
    return None


def open_file(path, top="/"):
    """Opens `path` for reading without following a link anywhere in it
    (and without waiting, should it be a pipe)."""
    top = top.rstrip("/")
    parts = [part for part in path[len(top):].split("/") if part]
    fd = os.open(top or "/", os.O_PATH | os.O_DIRECTORY)
    try:
        for part in parts[:-1]:
            inner = os.open(part, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = inner
        return os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NOCTTY | os.O_NONBLOCK, dir_fd=fd)
    finally:
        os.close(fd)


def has_acl(target, name="system.posix_acl_access"):
    """Whether the file (a path or an open handle) carries an access list;
    with name "system.posix_acl_default", whether a folder gives one to new
    files. Where it can't be told, it is taken to: the careful answer."""
    try:
        os.getxattr(target, name)
        return True
    except OSError as error:
        return error.errno not in (errno.ENODATA, errno.ENOTSUP)


def readable_mask(mode, target):
    """Umask bits that keep a result from being more readable than the file
    `target` (a path or an open handle) of `mode`. With an access list the
    mode's group bits are only its mask, so the file counts as private."""
    if has_acl(target):
        return 0o077
    return (0 if mode & stat.S_IRGRP else 0o070) | (0 if mode & stat.S_IROTH else 0o007)


def may_convert_into(folder, needed):
    """Whether a result that needs the umask bits `needed` can be made in
    `folder`: not when the folder hands new files an access list of its
    own, which no umask restrains."""
    return not needed or not has_acl(folder, "system.posix_acl_default")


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


def stage(fd, name, staging, index):
    """Copies the open regular file `fd` into `staging` as `name`.
    StagingError if the copy can't be made."""
    try:
        if not os.path.isdir(staging):
            os.makedirs(staging, 0o700)
        folder = os.path.join(staging, str(index))
        os.mkdir(folder, 0o700)
        target = os.path.join(folder, name)
    except OSError as error:
        raise StagingError(error)
    copy_into(fd, target)
    return target


def check(staging, paths, uid, top="/"):
    files = []
    staged = False
    staging_failed = False
    mask = os.umask(0o077)
    os.umask(mask)
    for index, path in enumerate(paths):
        entry = {"path": path, "use": path, "ok": False}
        files.append(entry)
        if not path.startswith("/"):
            continue
        try:
            if stays_put(path, uid, top):
                # Nobody else can change it: it is what it is now.
                mode = os.lstat(path).st_mode
                if stat.S_ISREG(mode):
                    needed = readable_mask(mode, path)
                    if not may_convert_into(os.path.dirname(path), needed):
                        entry["why"] = "acl"
                        continue
                    mask |= needed
                    entry["ok"] = True
                continue
            real = resolve(path, uid, top)
            if real is None:
                continue
            fd = open_file(real, top)
            try:
                # One open handle: checked, then copied from.
                mode = os.fstat(fd).st_mode
                if not stat.S_ISREG(mode):
                    continue
                needed = readable_mask(mode, fd)
                if not may_convert_into(os.path.dirname(path), needed):
                    entry["why"] = "acl"
                    continue
                os.set_blocking(fd, True)
                staged = True
                entry["use"] = stage(fd, os.path.basename(path), staging, index)
                mask |= needed
                entry["ok"] = True
            finally:
                os.close(fd)
        except StagingError:
            staging_failed = True
        except OSError:
            continue
    return {"files": files, "staged": staged, "stagingFailed": staging_failed, "umask": "%04o" % mask}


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
