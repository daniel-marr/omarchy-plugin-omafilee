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

import errno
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


class Walked:
    """What walk() opened. `fd`: the file (or, with want_dir, the folder).
    `path`: with want_dir, the folder's path as walked (links resolved).
    `chosen_fd`, `chosen`: the folder the path's own last part was looked up
    in (for a link, the link's folder), opened in this same walk, and its
    path as walked. `trusted`: nobody but this user or root could have
    changed any part of the way, and it went through no link, "." or "..".
    close() closes what is open."""

    def __init__(self, fd, path, chosen_fd, chosen, trusted):
        self.fd, self.path, self.chosen_fd, self.chosen, self.trusted = fd, path, chosen_fd, chosen, trusted

    def close(self):
        for fd in (self.fd, self.chosen_fd):
            if fd is not None:
                os.close(fd)


def walk(path, uid, top="/", want_dir=False):
    """Opens what `path` names, one part at a time from `top`, never letting
    the system follow a link on its own. Returns a Walked; raises Refused."""
    top = top.rstrip("/") or "/"
    if not (path == top or path.startswith(top.rstrip("/") + "/")):
        raise Refused(path)
    original = parts_of(path[len(top.rstrip("/")):])
    if not want_dir and (not original or original[-1] in (".", "..")):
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
    # Each part, and whether it is the last part of `path` itself (not of a
    # link's target): its folder is the one the file was chosen in.
    pending = [(part, i == len(original) - 1) for i, part in enumerate(original)]
    trusted = True
    links = 0
    chosen_fd = None
    chosen = ""
    try:
        while pending:
            part, own_last = pending.pop(0)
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
            if own_last and not want_dir:
                chosen_fd = os.dup(here)
                chosen = joined(names)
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
                pending = [(p, False) for p in parts_of(target)] + pending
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
                walked = Walked(fd, "", chosen_fd, chosen, trusted)
                chosen_fd = None
                return walked
            try:
                fd = os.open(part, DIR_FLAGS, dir_fd=here)
            except OSError as error:
                raise Refused(error)
            stack.append(fd)
            names.append(part)
        if not want_dir:
            # Ended on a folder where a file was wanted.
            raise Refused(path)
        return Walked(stack.pop(), joined(names), None, "", trusted)
    finally:
        for fd in stack:
            os.close(fd)
        if chosen_fd is not None:
            os.close(chosen_fd)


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
            walked = walk(path, uid, top)
        except (Refused, OSError):
            continue
        fd = walked.fd
        try:
            # Results go beside the file as chosen (a link: beside the link):
            # the folder this same walk looked the file up in.
            folder = os.fstat(walked.chosen_fd)
            entry["folder"] = [str(folder.st_dev), str(folder.st_ino)]
            entry["dir"] = walked.chosen
            entry["mode"] = stat.S_IMODE(os.fstat(fd).st_mode)
            if walked.trusted:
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
            walked.close()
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


class Made:
    """Something placing created: `name` in its folder, with the inode it
    had when created, and for a folder what was made inside it. Cleanup
    removes only these, each only while its name still has that inode."""

    def __init__(self, name, inode, children=None):
        self.name, self.inode, self.children = name, inode, children


class FolderReplaced(OSError):
    """A folder just made was not the one opened: left alone."""


def copy_all(src, out):
    while True:
        chunk = os.read(src, COPY_CHUNK)
        if not chunk:
            return
        while chunk:
            chunk = chunk[os.write(out, chunk):]


def place_file(source, dest_fd, name, mode):
    """Copies the result file `source` to a new `name` in `dest_fd`.

    The copy is written as a file with no name (O_TMPFILE) and given `name`
    only once complete; the name is never taken over if it exists. So a
    failed copy leaves nothing, and nothing is ever removed by name. Where
    the filesystem can't do that, the file is created new (O_EXCL), and a
    failed copy is emptied through its own handle and left, not removed:
    in a shared folder, a name can be pointed at another file in between."""
    src = os.open(source, FILE_FLAGS)
    try:
        if not stat.S_ISREG(os.fstat(src).st_mode):
            raise OSError("not a regular file: %s" % source)
        os.set_blocking(src, True)
        try:
            out = os.open(".", os.O_TMPFILE | os.O_WRONLY | os.O_CLOEXEC, mode, dir_fd=dest_fd)
        except OSError as error:
            if error.errno not in (errno.EOPNOTSUPP, errno.EISDIR, errno.EINVAL):
                raise
            out = None
        if out is not None:
            try:
                copy_all(src, out)
                os.link("/proc/self/fd/%d" % out, name, dst_dir_fd=dest_fd, follow_symlinks=True)
                return Made(name, os.fstat(out).st_ino)
            finally:
                os.close(out)
        out = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, mode, dir_fd=dest_fd)
        try:
            copy_all(src, out)
        except BaseException:
            try:
                os.ftruncate(out, 0)
            except OSError:
                pass
            raise
        finally:
            os.close(out)
        return None
    finally:
        os.close(src)


def place_folder(source, dest_fd, name, mode, uid):
    """Copies the result folder `source` to a new folder `name` in
    `dest_fd`. Only a folder that is this user's and empty when opened is
    written to: anything else at that name (another folder renamed over the
    new one) is left alone. If any part fails, what was made is removed
    again, so no half result is left beside the original."""
    os.mkdir(name, folder_mode(mode), dir_fd=dest_fd)
    try:
        sub = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=dest_fd)
    except OSError:
        raise FolderReplaced(name)
    try:
        st = os.fstat(sub)
        if st.st_uid != uid or os.listdir(sub):
            raise FolderReplaced(name)
        made = Made(name, st.st_ino, [])
        try:
            for entry in sorted(os.listdir(source)):
                child = place_entry(os.path.join(source, entry), sub, entry, mode, uid)
                if child:
                    made.children.append(child)
        except BaseException:
            for child in reversed(made.children):
                remove_made(sub, child)
            made.children = []
            remove_made(dest_fd, made)
            raise
        return made
    finally:
        os.close(sub)


def remove_made(dir_fd, made):
    """Removes what `made` records from the open folder `dir_fd`: each entry
    only while its name still has the inode it was created with."""
    try:
        st = os.lstat(made.name, dir_fd=dir_fd)
        if st.st_ino != made.inode:
            return
        if made.children is None:
            os.unlink(made.name, dir_fd=dir_fd)
            return
        sub = os.open(made.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=dir_fd)
        try:
            if os.fstat(sub).st_ino != made.inode:
                return
            for child in reversed(made.children):
                remove_made(sub, child)
        finally:
            os.close(sub)
        # Only if empty: anything not made here stays, and so does its folder.
        os.rmdir(made.name, dir_fd=dir_fd)
    except OSError:
        pass


def place_entry(source, dest_fd, name, mode, uid):
    """Places one result; returns what it made, or None if nothing."""
    st = os.lstat(source)
    if stat.S_ISDIR(st.st_mode):
        return place_folder(source, dest_fd, name, mode, uid)
    if stat.S_ISREG(st.st_mode):
        return place_file(source, dest_fd, name, mode)
    # Anything else a converter might leave (a link) is not carried over.
    return None


def place(results, folder, device, inode, mode, uid, top="/"):
    """Copies everything in `results` into `folder`, which must be the folder
    (device, inode) the check found the chosen files in."""
    names = sorted(os.listdir(results)) if os.path.isdir(results) else []
    outcome = {"placed": {}, "failed": [], "folderChanged": False}
    try:
        dest = walk(folder, uid, top, want_dir=True).fd
    except (Refused, OSError):
        dest = None
    if dest is not None:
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
