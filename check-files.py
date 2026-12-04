#!/usr/bin/python3
"""Checks the files OmaFilee is about to convert and binds each one to the
file the user chose; afterwards, saves the results of private copies.

    check-files.py <staging folder> <path>...
    check-files.py --place <results folder> <folder>

Checking, for each path:

- If no other user can change the way to it (no part of the path is a link,
  every folder on it is owned by this user or root and writable by nobody
  else, or is a sticky folder such as /tmp in which the next folder is this
  user's) and nobody else can add entries to its own folder, it is
  converted where it is, if it is a regular file: nobody else can swap it
  between this check and the conversion, or get in the way of its results.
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
     "staged": bool, "stagingFailed": bool, "umask": <octal string>,
     "results": <folder, or "">}

Results. A file converted where it is has its results written beside it by
the converter, which must run with "umask": this process's, plus no access
for anyone else if one of those files is private (not readable by everyone,
or carrying an access list, whose group bits say little). When anything was
copied, the converter must instead write into "results", a private folder,
and --place saves from there (a private file in a folder whose default
access list would override the umask is copied too, for that reason).

Placing copies everything in <results folder> into <folder>, reached the
same way as an input (no link of anyone else's followed). Every file is
created new, which never follows a link or replaces anything (a taken name
gets " (2)", as Filee does), and is made private to this user before any
content is written, whatever the folder's defaults; folders likewise.
Nothing is ever removed: a result that fails partway is reported and left.
Prints:

    {"placed": {<result path>: <saved path>}, "failed": [<result path>...]}

"stagingFailed" is true when a file was fine but the private copy couldn't be
made (a full or unwritable cache), so the dial can say so.

Exit codes: 0 done (see the JSON), 2 wrong arguments. Started by
Converter.qml with python3 -I. Standard library only.
"""

import errno
import json
import os
import stat
import sys

COPY_CHUNK = 1 << 20
MAX_LINKS = 40
MAX_NAME_TRIES = 1000
NEW = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
FOLDER = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def only_trusted_can_change(directory, entry, uid, sticky=True):
    """Whether only this user or root can replace `entry` inside `directory`.
    With sticky=False, whether only they can make entries there at all."""
    st = os.stat(directory)
    if st.st_uid not in (uid, 0):
        return False
    mode = st.st_mode
    # Group write counts as shared: a group's members can't all be listed
    # reliably (some belong through their primary group only).
    if not mode & (stat.S_IWOTH | stat.S_IWGRP):
        return True
    # A sticky folder (/tmp): others can add entries but not replace someone else's.
    if sticky and mode & stat.S_ISVTX:
        try:
            return os.lstat(os.path.join(directory, entry)).st_uid in (uid, 0)
        except OSError:
            return False
    return False


def stays_put(path, uid, top="/"):
    """Nobody but this user or root can change what `path` names: no part of
    it is a link (a link's target could lie anywhere, through further links),
    and every folder from / down can only be changed by this user or root.
    In the file's own folder nobody else may even add entries (so not a
    sticky folder such as /tmp): the converter writes its results there.
    (`top` is where the walk starts, for the tests.)"""
    if not path.startswith(top.rstrip("/") + "/"):
        return False
    parts = [part for part in path[len(top.rstrip("/")):].split("/") if part]
    if any(part in (".", "..") for part in parts):
        return False
    directory = top
    for i, part in enumerate(parts):
        if not only_trusted_can_change(directory, part, uid, sticky=i < len(parts) - 1):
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


def open_file(path, top="/", flags=os.O_RDONLY | os.O_NOFOLLOW | os.O_NOCTTY | os.O_NONBLOCK):
    """Opens `path` for reading without following a link anywhere in it
    (and without waiting, should it be a pipe); with flags=FOLDER, a folder."""
    top = top.rstrip("/")
    parts = [part for part in path[len(top):].split("/") if part]
    fd = os.open(top or "/", os.O_PATH | os.O_DIRECTORY)
    try:
        for part in parts[:-1]:
            inner = os.open(part, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = inner
        return os.open(parts[-1], flags, dir_fd=fd)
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


def is_private(mode, target):
    """Whether the file `target` (a path or an open handle) of `mode` is
    not everyone's to read. With an access list it counts as private: the
    mode's bits then say little about who may read it."""
    return not mode & stat.S_IROTH or has_acl(target)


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
            real = path
            if stays_put(path, uid, top):
                # Nobody else can change it: it is what it is now.
                mode = os.lstat(path).st_mode
                if not stat.S_ISREG(mode):
                    continue
                private = is_private(mode, path)
                if not (private and has_acl(os.path.dirname(path), "system.posix_acl_default")):
                    if private:
                        mask |= 0o077
                    entry["ok"] = True
                    continue
                # Private, in a folder whose defaults no umask restrains:
                # copied, so its results are saved private by --place.
            else:
                real = resolve(path, uid, top)
                if real is None:
                    continue
            fd = open_file(real, top)
            try:
                # One open handle: checked, then copied from.
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    continue
                os.set_blocking(fd, True)
                staged = True
                entry["use"] = stage(fd, os.path.basename(path), staging, index)
                entry["ok"] = True
            finally:
                os.close(fd)
        except StagingError:
            staging_failed = True
        except OSError:
            continue
    results = ""
    if staged and not staging_failed:
        results = os.path.join(staging, "out")
        try:
            os.mkdir(results, 0o700)
        except OSError:
            staging_failed = True
            results = ""
    return {"files": files, "staged": staged, "stagingFailed": staging_failed,
            "umask": "%04o" % mask, "results": results}


def names_for(name):
    """`name`, then "stem (2).ext", "stem (3).ext"... as Filee names a taken result."""
    yield name
    stem, ext = os.path.splitext(name)
    for n in range(2, MAX_NAME_TRIES):
        yield "%s (%d)%s" % (stem, n, ext)


def place_entry(source, dest_fd, name, uid):
    """Copies the result `source` (a file, or a folder of them) to a new
    `name` in the open folder `dest_fd`, private to this user from the
    start. FileExistsError if the name is taken; nothing is replaced."""
    mode = os.lstat(source).st_mode
    if stat.S_ISREG(mode):
        out = os.open(name, NEW, 0o600, dir_fd=dest_fd)
        try:
            # Before any content: a folder's default access list can't widen it.
            os.fchmod(out, 0o600)
            with open(source, "rb") as result:
                while True:
                    chunk = result.read(COPY_CHUNK)
                    if not chunk:
                        break
                    while chunk:
                        chunk = chunk[os.write(out, chunk):]
        finally:
            os.close(out)
    elif stat.S_ISDIR(mode):
        os.mkdir(name, 0o700, dir_fd=dest_fd)
        sub = os.open(name, FOLDER, dir_fd=dest_fd)
        try:
            # Only the folder just made: this user's, and still empty.
            if os.fstat(sub).st_uid != uid or os.listdir(sub):
                raise OSError(errno.EBUSY, "not the folder just made", name)
            os.fchmod(sub, 0o700)
            for child in sorted(os.listdir(source)):
                try:
                    place_entry(os.path.join(source, child), sub, child, uid)
                except FileExistsError as error:
                    # Inside a new, private folder nothing can be taken.
                    raise OSError(errno.EBUSY, "folder changed", child) from error
        finally:
            os.close(sub)
    # Anything else a converter might leave (a link) is not carried over.


def place(results, folder, uid, top="/"):
    """Saves everything in `results` into `folder`."""
    names = sorted(os.listdir(results)) if os.path.isdir(results) else []
    outcome = {"placed": {}, "failed": []}
    try:
        real = resolve(folder, uid, top)
        dest = open_file(real, top, FOLDER) if real else None
    except OSError:
        dest = None
    if dest is None:
        outcome["failed"] = [os.path.join(results, name) for name in names]
        return outcome
    try:
        for name in names:
            source = os.path.join(results, name)
            for candidate in names_for(name):
                try:
                    place_entry(source, dest, candidate, uid)
                except FileExistsError:
                    continue
                except OSError:
                    outcome["failed"].append(source)
                    break
                outcome["placed"][source] = os.path.join(folder, candidate)
                break
            else:
                outcome["failed"].append(source)
    finally:
        os.close(dest)
    return outcome


def main():
    args = [os.fsdecode(arg) for arg in sys.argv[1:]]
    if len(args) == 3 and args[0] == "--place" and args[1].startswith("/") and args[2].startswith("/"):
        result = place(args[1], args[2], os.getuid())
    elif len(args) >= 2 and args[0].startswith("/"):
        result = check(args[0], args[1:], os.getuid())
    else:
        print("usage: check-files.py <staging folder> <path>... | --place <results folder> <folder>", file=sys.stderr)
        return 2
    json.dump(result, sys.stdout, ensure_ascii=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
