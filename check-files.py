#!/usr/bin/python3
"""Checks the files OmaFilee is about to convert, binds each one to the file
that was checked, and puts the results of private copies where they belong.

    check-files.py <staging folder> <path>...
    check-files.py --place <results folder> <folder> <device> <inode> <mode>

Checking. Each path is opened one part at a time, from / down, never letting
the system follow a link on its own:

- A link is followed only where nobody but this user or root could have
  made or changed it (its folder is theirs and writable by nobody else, or
  it is sticky and the link is theirs). A link in a folder others can write
  to is refused: whoever made it could point it at any file of this user's.
- What is opened at the end must be a regular file, checked through the
  open handle. A folder, a device or a pipe is refused, whatever its name.
- If nobody else could change any part of the way to it, and it was reached
  without links, it is converted where it is.
- Otherwise the private copy is made from that same open handle, so what is
  converted is exactly what was checked; and the results are converted into
  the staging folder, not beside the original (see placing).

Prints one JSON document:

    {"files": [{"path": <as given>, "use": <path to convert>, "ok": bool,
                "dir": <its folder>, "folder": [device, inode],
                "mode": <permission bits>}],
     (device and inode as decimal strings: they can exceed what JSON readers keep exact)
     "staged": bool, "stagingFailed": bool, "results": <folder or "">}

"dir" is the folder of the path as given, opened the same way and with its
links resolved (results go beside the file as chosen: for a link, beside the
link), and "folder" that folder's identity as it was opened; "mode" is the
file's permission bits. "results" is where the converter must write when
anything was copied. "stagingFailed" is true when a file was fine but the
private copy couldn't be made (a full or unwritable cache).

Placing. After a conversion of copies, everything in <results folder> is
copied into <folder>, which is opened the same way as above and must still be
the folder the files were found in (<device> and <inode>). Nothing there is
replaced or written through: each result is created new (a taken name gets
" (2)", as Filee does), files with no more permission than <mode> and folders
with the matching read and search bits. Prints:

    {"placed": {<result path>: <placed path>}, "failed": [<result path>...],
     "folderChanged": bool}

Exit codes: 0 done (see the JSON), 2 wrong arguments. Started by
Converter.qml with python3 -I. Standard library only.
"""

import json
import os
import stat
import sys

COPY_CHUNK = 1 << 20
MAX_LINKS = 40
MAX_NAME_TRIES = 1000

DIR_FLAGS = os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
FILE_FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NOCTTY | os.O_NONBLOCK | os.O_CLOEXEC


class Refused(Exception):
    """The path can't be used: a link others could change, not a regular
    file, missing, or unreadable."""


class StagingError(Exception):
    """The input was fine; the private copy couldn't be written."""


def only_trusted_can_change(dir_fd, entry, uid):
    """Whether only this user or root can replace `entry` in the open folder."""
    st = os.fstat(dir_fd)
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
            return os.lstat(entry, dir_fd=dir_fd).st_uid in (uid, 0)
        except OSError:
            return False
    return False


def parts_of(path):
    return [part for part in path.split("/") if part]


def joined(names):
    return "/" + "/".join(part for name in names for part in parts_of(name))


def walk(path, uid, top="/", want_dir=False):
    """Opens what `path` names, one part at a time from `top`.

    Returns (fd, parent_fd, trusted, walked): the open file (or folder,
    with want_dir), the folder it was found in, whether nobody but this user
    or root could have changed any part of the way there, links and "." or
    ".." included, and the path actually walked, every link resolved: the
    folder's own with want_dir, else the file's folder. The caller closes
    both fds. Raises Refused."""
    top = top.rstrip("/") or "/"
    if not (path == top or path.startswith(top.rstrip("/") + "/")):
        raise Refused(path)
    try:
        root_fd = os.open(top, DIR_FLAGS)
    except OSError as error:
        raise Refused(error)
    # The folders walked through, innermost last: ".." goes back to the one
    # actually walked through, as the system does for a resolved path.
    stack = [root_fd]
    # The name of each folder in `stack`, from the top: the walked path.
    names = [top]
    pending = parts_of(path[len(top.rstrip("/")):])
    trusted = True
    links = 0
    try:
        while pending:
            part = pending.pop(0)
            if part == ".":
                trusted = False
                continue
            if part == "..":
                trusted = False
                if len(stack) > 1:
                    os.close(stack.pop())
                    names.pop()
                continue
            here = stack[-1]
            last = not pending
            safe_entry = only_trusted_can_change(here, part, uid)
            try:
                st = os.lstat(part, dir_fd=here)
            except OSError as error:
                raise Refused(error)
            if stat.S_ISLNK(st.st_mode):
                # Followed only if nobody else could have put it there.
                links += 1
                if not safe_entry or links > MAX_LINKS:
                    raise Refused(path)
                trusted = False
                try:
                    target = os.readlink(part, dir_fd=here)
                except OSError as error:
                    raise Refused(error)
                if target.startswith("/"):
                    # An absolute target starts again from the top (or /).
                    base = top if target == top or target.startswith(top.rstrip("/") + "/") else "/"
                    try:
                        restart = os.open(base, DIR_FLAGS)
                    except OSError as error:
                        raise Refused(error)
                    for fd in stack:
                        os.close(fd)
                    stack = [restart]
                    names = [base]
                    target = target[len(base.rstrip("/")):]
                pending = parts_of(target) + pending
                continue
            trusted = trusted and safe_entry
            if last and not want_dir:
                # The file itself: never through a link, never a pipe that
                # would block, and a regular file as opened.
                try:
                    fd = os.open(part, FILE_FLAGS, dir_fd=here)
                except OSError as error:
                    raise Refused(error)
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    os.close(fd)
                    raise Refused(path)
                parent = stack.pop()
                return fd, parent, trusted, joined(names)
            try:
                fd = os.open(part, DIR_FLAGS, dir_fd=here)
            except OSError as error:
                raise Refused(error)
            stack.append(fd)
            names.append(part)
        if not want_dir:
            # Ended on a folder where a file was wanted.
            raise Refused(path)
        if len(stack) < 2:
            # The top itself (/): its own parent, as the system has it.
            fd = stack.pop()
            return fd, os.dup(fd), trusted, joined(names)
        walked = joined(names)
        fd = stack.pop()
        parent = stack.pop()
        return fd, parent, trusted, walked
    finally:
        for fd in stack:
            os.close(fd)


def copy_into(fd, target):
    """Copies from `fd` to a new `target`. Reading fails with OSError (the
    input); creating, writing or closing the copy with StagingError."""
    try:
        out = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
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
    """Copies the open regular file `fd` into `staging` as `name`, reading
    from the start. StagingError if the copy can't be made."""
    try:
        os.makedirs(staging, 0o700, exist_ok=True)
        folder = os.path.join(staging, str(index))
        os.mkdir(folder, 0o700)
        target = os.path.join(folder, name)
    except OSError as error:
        raise StagingError(error)
    # A file opened without blocking reads the same as any other.
    os.set_blocking(fd, True)
    copy_into(fd, target)
    return target


def check(staging, paths, uid, top="/"):
    files = []
    staged = False
    staging_failed = False
    for index, path in enumerate(paths):
        entry = {"path": path, "use": path, "ok": False}
        files.append(entry)
        if not path.startswith("/"):
            continue
        try:
            fd, parent, trusted, _ = walk(path, uid, top)
        except (Refused, OSError):
            continue
        try:
            # Results go beside the file as chosen (a link: beside the link),
            # in its folder opened the same way.
            chosen = walk(os.path.dirname(path), uid, top, want_dir=True)
        except (Refused, OSError):
            os.close(fd)
            os.close(parent)
            continue
        try:
            folder = os.fstat(chosen[0])
            entry["folder"] = [str(folder.st_dev), str(folder.st_ino)]
            entry["dir"] = chosen[3]
            entry["mode"] = stat.S_IMODE(os.fstat(fd).st_mode)
            if trusted:
                entry["ok"] = True
                continue
            staged = True
            entry["use"] = stage(fd, os.path.basename(path), staging, index)
            entry["ok"] = True
        except StagingError:
            entry["use"] = path
            staging_failed = True
        except OSError:
            entry["use"] = path
        finally:
            os.close(fd)
            os.close(parent)
            os.close(chosen[0])
            os.close(chosen[1])
    results = ""
    if staged and not staging_failed:
        results = os.path.join(staging, "out")
        try:
            os.mkdir(results, 0o700)
        except OSError:
            staging_failed = True
            results = ""
    return {"files": files, "staged": staged, "stagingFailed": staging_failed, "results": results}


# ------------------------------------------------------------------ placing

def folder_mode(mode):
    """A folder's bits for files of `mode`: read and search wherever reading is allowed."""
    bits = 0o700
    if mode & stat.S_IRGRP:
        bits |= 0o050
    if mode & stat.S_IROTH:
        bits |= 0o005
    return bits


def names_for(name):
    """`name`, then "stem (2).ext", "stem (3).ext"... as Filee names a taken result."""
    yield name
    stem, ext = os.path.splitext(name)
    if not stem:
        stem, ext = name, ""
    for n in range(2, MAX_NAME_TRIES):
        yield "%s (%d)%s" % (stem, n, ext)


def place_file(source, dest_fd, name, mode):
    """Copies the result file `source` to a new `name` in `dest_fd`."""
    src = os.open(source, FILE_FLAGS)
    try:
        if not stat.S_ISREG(os.fstat(src).st_mode):
            raise OSError("not a regular file: %s" % source)
        os.set_blocking(src, True)
        out = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, mode, dir_fd=dest_fd)
        try:
            while True:
                chunk = os.read(src, COPY_CHUNK)
                if not chunk:
                    break
                while chunk:
                    chunk = chunk[os.write(out, chunk):]
        except BaseException:
            os.close(out)
            os.unlink(name, dir_fd=dest_fd)
            raise
        os.close(out)
    finally:
        os.close(src)


def place_folder(source, dest_fd, name, mode, uid):
    """Copies the result folder `source` to a new folder `name` in `dest_fd`.
    If any part fails, the folder made here is removed again: no half
    result is left beside the original."""
    os.mkdir(name, folder_mode(mode), dir_fd=dest_fd)
    try:
        sub = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=dest_fd)
    except OSError:
        remove_made(dest_fd, name, uid)
        raise
    try:
        # The folder just made, still: not one put in its place by someone else.
        if os.fstat(sub).st_uid != uid:
            raise FolderReplaced(name)
        for entry in sorted(os.listdir(source)):
            place_entry(os.path.join(source, entry), sub, entry, mode, uid)
    except FolderReplaced:
        os.close(sub)
        raise
    except BaseException:
        empty_made(sub, uid)
        os.close(sub)
        remove_made(dest_fd, name, uid)
        raise
    os.close(sub)


class FolderReplaced(OSError):
    """A folder just made was replaced by someone else's: left alone."""


def empty_made(dir_fd, uid):
    """Empties a folder this run made, through its open handle. Nobody else
    can write to it (its bits never allow it), so what is in it is ours."""
    for entry in os.listdir(dir_fd):
        try:
            st = os.lstat(entry, dir_fd=dir_fd)
            if st.st_uid != uid:
                continue
            if stat.S_ISDIR(st.st_mode):
                sub = os.open(entry, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=dir_fd)
                try:
                    empty_made(sub, uid)
                finally:
                    os.close(sub)
                os.rmdir(entry, dir_fd=dir_fd)
            else:
                os.unlink(entry, dir_fd=dir_fd)
        except OSError:
            pass


def remove_made(dest_fd, name, uid):
    """Removes the (emptied) folder `name` this run made in `dest_fd`."""
    try:
        if os.lstat(name, dir_fd=dest_fd).st_uid == uid:
            os.rmdir(name, dir_fd=dest_fd)
    except OSError:
        pass


def place_entry(source, dest_fd, name, mode, uid):
    st = os.lstat(source)
    if stat.S_ISDIR(st.st_mode):
        place_folder(source, dest_fd, name, mode, uid)
    elif stat.S_ISREG(st.st_mode):
        place_file(source, dest_fd, name, mode)
    # Anything else a converter might leave (a link) is not carried over.


def place(results, folder, device, inode, mode, uid, top="/"):
    """Copies everything in `results` into `folder`, which must be the folder
    (device, inode) the inputs were found in."""
    names = sorted(os.listdir(results)) if os.path.isdir(results) else []
    outcome = {"placed": {}, "failed": [], "folderChanged": False}
    try:
        dest, parent, _, _ = walk(folder, uid, top, want_dir=True)
    except (Refused, OSError):
        dest = None
    if dest is not None:
        os.close(parent)
        st = os.fstat(dest)
        if (st.st_dev, st.st_ino) != (device, inode):
            os.close(dest)
            dest = None
    if dest is None:
        outcome["folderChanged"] = True
        outcome["failed"] = [os.path.join(results, name) for name in names]
        return outcome
    mode &= 0o666
    try:
        for name in names:
            source = os.path.join(results, name)
            for candidate in names_for(name):
                try:
                    place_entry(source, dest, candidate, mode, uid)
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
    args = sys.argv[1:]
    if args[:1] == ["--place"]:
        try:
            results, folder = os.fsdecode(args[1]), os.fsdecode(args[2])
            device, inode, mode = int(args[3]), int(args[4]), int(args[5])
            if len(args) != 6 or not results.startswith("/") or not folder.startswith("/"):
                raise ValueError
        except (IndexError, ValueError):
            print("usage: check-files.py --place <results folder> <folder> <device> <inode> <mode>", file=sys.stderr)
            return 2
        result = place(results, folder, device, inode, mode, os.getuid())
    else:
        if len(args) < 2 or not args[0].startswith("/"):
            print("usage: check-files.py <staging folder> <path>...", file=sys.stderr)
            return 2
        result = check(args[0], [os.fsdecode(arg) for arg in args[1:]], os.getuid())
    json.dump(result, sys.stdout, ensure_ascii=True)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
