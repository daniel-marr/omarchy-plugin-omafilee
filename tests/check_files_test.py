"""Tests for check-files.py: python3 -I -m unittest discover -s tests -p '*_test.py'"""

import importlib.util
import os
import stat
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("check_files", os.path.join(HERE, "..", "check-files.py"))
check_files = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_files)


class CheckFilesTest(unittest.TestCase):
    def setUp(self):
        # A private folder of this user's, under a temporary folder that may
        # itself be shared (/tmp is sticky): the tests build below it.
        self.tmp = tempfile.mkdtemp()
        os.chmod(self.tmp, 0o700)
        self.uid = os.getuid()
        self.staging = os.path.join(self.tmp, "staging")

    def tearDown(self):
        for root, dirs, _ in os.walk(self.tmp):
            for name in dirs:
                os.chmod(os.path.join(root, name), 0o700)
        import shutil
        shutil.rmtree(self.tmp)

    def write(self, path, data=b"image"):
        with open(path, "wb") as f:
            f.write(data)
        return path

    def run_check(self, paths):
        # The temporary folder's own ancestors are outside the test's control;
        # paths are checked from the private folder down.
        return check_files.check(self.staging, paths, self.uid, top=self.tmp)

    def test_file_in_private_folder_is_used_where_it_is(self):
        photo = self.write(os.path.join(self.tmp, "photo.png"))
        result = self.run_check([photo])
        self.assertEqual(result["files"], [{"path": photo, "use": photo, "ok": True}])
        self.assertRegex(result["umask"], "^0[0-7]{3}$")
        self.assertFalse(result["staged"])
        self.assertFalse(os.path.exists(self.staging))

    def test_folder_named_like_a_file_is_refused(self):
        folder = os.path.join(self.tmp, "photos.png")
        os.mkdir(folder)
        self.write(os.path.join(folder, "inside.png"))
        result = self.run_check([folder])
        self.assertFalse(result["files"][0]["ok"])

    def test_file_in_folder_anyone_can_write_is_copied(self):
        shared = os.path.join(self.tmp, "shared")
        os.mkdir(shared)
        os.chmod(shared, 0o777)
        photo = self.write(os.path.join(shared, "photo.png"), b"the chosen file")
        result = self.run_check([photo])
        entry = result["files"][0]
        self.assertTrue(entry["ok"])
        self.assertTrue(result["staged"])
        self.assertNotEqual(entry["use"], photo)
        self.assertTrue(entry["use"].startswith(self.staging + "/"))
        self.assertEqual(os.path.basename(entry["use"]), "photo.png")
        with open(entry["use"], "rb") as f:
            self.assertEqual(f.read(), b"the chosen file")
        self.assertEqual(stat.S_IMODE(os.stat(self.staging).st_mode), 0o700)

    def test_own_file_in_sticky_shared_folder_is_copied(self):
        # Nobody else can replace it there, but anyone can make entries where
        # its results would go: converted from a copy, results saved by --place.
        sticky = os.path.join(self.tmp, "sticky")
        os.mkdir(sticky)
        os.chmod(sticky, 0o1777)
        photo = self.write(os.path.join(sticky, "photo.png"))
        result = self.run_check([photo])
        self.assertTrue(result["files"][0]["ok"])
        self.assertTrue(result["staged"])
        self.assertTrue(result["files"][0]["use"].startswith(self.staging + "/"))

    def test_own_folder_inside_a_sticky_folder_is_used_where_it_is(self):
        # /tmp/mine/photo.png: the sticky folder is only on the way.
        sticky = os.path.join(self.tmp, "sticky")
        os.mkdir(sticky)
        os.chmod(sticky, 0o1777)
        mine = os.path.join(sticky, "mine")
        os.mkdir(mine, 0o700)
        photo = self.write(os.path.join(mine, "photo.png"))
        result = self.run_check([photo])
        self.assertEqual(result["files"][0]["use"], photo)
        self.assertFalse(result["staged"])

    def test_link_into_shared_folder_is_copied(self):
        shared = os.path.join(self.tmp, "shared")
        os.mkdir(shared)
        os.chmod(shared, 0o777)
        target = self.write(os.path.join(shared, "photo.png"))
        link = os.path.join(self.tmp, "link.png")
        os.symlink(target, link)
        entry = self.run_check([link])["files"][0]
        self.assertTrue(entry["ok"])
        self.assertNotEqual(entry["use"], link)

    def test_link_inside_private_folder_is_copied(self):
        # A link's target could lead anywhere, through further links: copied.
        target = self.write(os.path.join(self.tmp, "photo.png"))
        link = os.path.join(self.tmp, "link.png")
        os.symlink(target, link)
        entry = self.run_check([link])["files"][0]
        self.assertTrue(entry["ok"])
        self.assertTrue(entry["use"].startswith(self.staging + "/"))

    def test_link_chain_through_shared_folder_is_refused(self):
        # chosen.png -> shared/hop -> photo.png: the middle link could be anyone's.
        shared = os.path.join(self.tmp, "shared")
        os.mkdir(shared)
        os.chmod(shared, 0o777)
        photo = self.write(os.path.join(self.tmp, "photo.png"))
        os.symlink(photo, os.path.join(shared, "hop"))
        chosen = os.path.join(self.tmp, "chosen.png")
        os.symlink(os.path.join(shared, "hop"), chosen)
        self.assertFalse(self.run_check([chosen])["files"][0]["ok"])

    def test_link_in_shared_folder_to_a_private_file_is_refused(self):
        # The review's case: someone who can write to the folder replaces the
        # picked file with a link to a file only this user can read.
        secret = self.write(os.path.join(self.tmp, "secret.txt"), b"private")
        os.chmod(secret, 0o600)
        shared = os.path.join(self.tmp, "shared")
        os.mkdir(shared)
        os.chmod(shared, 0o777)
        picked = os.path.join(shared, "photo.png")
        os.symlink(secret, picked)
        result = self.run_check([picked])
        self.assertFalse(result["files"][0]["ok"])
        self.assertFalse(os.path.exists(self.staging))

    def test_linked_folder_in_shared_folder_is_refused(self):
        private = os.path.join(self.tmp, "private")
        os.mkdir(private)
        self.write(os.path.join(private, "photo.png"))
        shared = os.path.join(self.tmp, "shared")
        os.mkdir(shared)
        os.chmod(shared, 0o777)
        os.symlink(private, os.path.join(shared, "photos"))
        self.assertFalse(self.run_check([os.path.join(shared, "photos", "photo.png")])["files"][0]["ok"])

    def test_own_linked_folder_still_works(self):
        # ~/Pictures -> elsewhere/pictures, a link nobody else could make.
        real = os.path.join(self.tmp, "elsewhere", "pictures")
        os.makedirs(real)
        self.write(os.path.join(real, "photo.png"), b"mine")
        os.symlink("elsewhere/pictures", os.path.join(self.tmp, "Pictures"))
        entry = self.run_check([os.path.join(self.tmp, "Pictures", "photo.png")])["files"][0]
        self.assertTrue(entry["ok"])
        with open(entry["use"], "rb") as f:
            self.assertEqual(f.read(), b"mine")

    def test_link_that_appears_after_resolving_is_not_followed(self):
        # open_file never follows a link, whatever resolve saw before.
        secret = self.write(os.path.join(self.tmp, "secret.txt"), b"private")
        link = os.path.join(self.tmp, "photo.png")
        os.symlink(secret, link)
        with self.assertRaises(OSError):
            check_files.open_file(link, self.tmp)

    def test_pipe_is_refused_without_waiting(self):
        shared = os.path.join(self.tmp, "shared")
        os.mkdir(shared)
        os.chmod(shared, 0o777)
        pipe = os.path.join(shared, "photo.png")
        os.mkfifo(pipe)
        self.assertFalse(self.run_check([pipe])["files"][0]["ok"])

    def test_result_is_never_more_readable_than_the_input(self):
        private = self.write(os.path.join(self.tmp, "private.png"))
        os.chmod(private, 0o600)
        public = self.write(os.path.join(self.tmp, "public.png"))
        os.chmod(public, 0o644)
        ours = os.umask(0o022)
        try:
            self.assertEqual(self.run_check([public])["umask"], "0022")
            self.assertEqual(self.run_check([public, private])["umask"], "0077")
            # Readable by its group only: which group a result gets isn't
            # known, so that is private too.
            os.chmod(private, 0o640)
            self.assertEqual(self.run_check([private])["umask"], "0077")
        finally:
            os.umask(ours)

    def test_group_writable_folder_is_copied(self):
        group = os.path.join(self.tmp, "group")
        os.mkdir(group)
        os.chmod(group, 0o770)
        photo = self.write(os.path.join(group, "photo.png"))
        self.assertNotEqual(self.run_check([photo])["files"][0]["use"], photo)

    def test_dot_dot_in_path_is_refused(self):
        # The chooser never gives one; what it would mean depends on links.
        sub = os.path.join(self.tmp, "sub")
        os.mkdir(sub)
        self.write(os.path.join(self.tmp, "photo.png"))
        self.assertFalse(self.run_check([os.path.join(sub, "..", "photo.png")])["files"][0]["ok"])

    def test_copy_that_cannot_be_written_is_a_staging_failure(self):
        shared = os.path.join(self.tmp, "shared")
        os.mkdir(shared)
        os.chmod(shared, 0o777)
        photo = self.write(os.path.join(shared, "photo.png"))
        blocked = os.path.join(self.tmp, "blocked")
        os.mkdir(blocked, 0o500)
        self.staging = os.path.join(blocked, "staging")
        result = self.run_check([photo])
        self.assertFalse(result["files"][0]["ok"])
        self.assertTrue(result["stagingFailed"])

    def test_copy_that_cannot_be_created_is_a_staging_failure(self):
        # Creating the copy itself fails (here: it already exists).
        source = self.write(os.path.join(self.tmp, "photo.png"))
        os.makedirs(os.path.join(self.staging, "0"))
        self.write(os.path.join(self.staging, "0", "taken.png"))
        fd = os.open(source, os.O_RDONLY)
        try:
            with self.assertRaises(check_files.StagingError):
                check_files.copy_into(fd, os.path.join(self.staging, "0", "taken.png"))
        finally:
            os.close(fd)

    def test_missing_and_relative_paths_are_refused(self):
        result = self.run_check([os.path.join(self.tmp, "gone.png"), "relative.png"])
        self.assertEqual([f["ok"] for f in result["files"]], [False, False])
        self.assertFalse(result["stagingFailed"])

    def setfacl(self, *args):
        import shutil
        import subprocess
        if not shutil.which("setfacl"):
            self.skipTest("setfacl is not installed")
        if subprocess.run(["setfacl", *args], capture_output=True).returncode != 0:
            self.skipTest("this filesystem has no access lists")

    def test_input_with_an_access_list_counts_as_private(self):
        # rw-r--r-- by its bits, but the group bits are only the list's mask.
        photo = self.write(os.path.join(self.tmp, "photo.png"))
        os.chmod(photo, 0o644)
        self.setfacl("-m", "u:nobody:r", photo)
        ours = os.umask(0o022)
        try:
            result = self.run_check([photo])
        finally:
            os.umask(ours)
        self.assertTrue(result["files"][0]["ok"])
        self.assertEqual(result["umask"], "0077")

    def test_private_file_is_copied_where_the_folder_sets_permissions(self):
        # A default access list reaches new files whatever the umask says:
        # the private file is copied, so --place saves its result private.
        folder = os.path.join(self.tmp, "team")
        os.mkdir(folder, 0o700)
        private = self.write(os.path.join(folder, "private.png"))
        public = self.write(os.path.join(folder, "public.png"))
        self.setfacl("-d", "-m", "u:nobody:r", folder)
        os.chmod(private, 0o600)
        self.setfacl("-b", public)
        os.chmod(public, 0o644)
        result = self.run_check([private, public])
        self.assertEqual([f["ok"] for f in result["files"]], [True, True])
        self.assertTrue(result["files"][0]["use"].startswith(self.staging + "/"))
        self.assertEqual(result["files"][1]["use"], public)
        self.assertEqual(result["results"], os.path.join(self.staging, "out"))

    def test_copy_comes_from_the_checked_handle(self):
        # Swapping the name after the file is opened changes nothing.
        shared = os.path.join(self.tmp, "shared")
        os.mkdir(shared)
        os.chmod(shared, 0o777)
        photo = self.write(os.path.join(shared, "photo.png"), b"checked")
        fd = check_files.open_file(photo, self.tmp)
        try:
            os.rename(photo, os.path.join(shared, "old.png"))
            self.write(photo, b"swapped in")
            copy = check_files.stage(fd, "photo.png", self.staging, 0)
        finally:
            os.close(fd)
        with open(copy, "rb") as f:
            self.assertEqual(f.read(), b"checked")


class PlaceTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        os.chmod(self.tmp, 0o700)
        self.uid = os.getuid()
        self.results = os.path.join(self.tmp, "staging", "out")
        os.makedirs(self.results, 0o700)
        self.folder = os.path.join(self.tmp, "shared")
        os.mkdir(self.folder)
        os.chmod(self.folder, 0o777)

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp)

    def write(self, path, data=b"result"):
        with open(path, "wb") as f:
            f.write(data)
        return path

    def read(self, path):
        with open(path, "rb") as f:
            return f.read()

    def place(self, folder=None):
        return check_files.place(self.results, folder or self.folder, self.uid, top=self.tmp)

    def test_result_is_saved_private(self):
        source = self.write(os.path.join(self.results, "photo.webp"))
        os.chmod(source, 0o644)
        outcome = self.place()
        saved = os.path.join(self.folder, "photo.webp")
        self.assertEqual(outcome, {"placed": {source: saved}, "failed": []})
        self.assertEqual(stat.S_IMODE(os.stat(saved).st_mode), 0o600)
        self.assertEqual(self.read(saved), b"result")

    def test_result_is_private_whatever_the_folders_defaults(self):
        import shutil
        import subprocess
        if not shutil.which("setfacl") or subprocess.run(
                ["setfacl", "-d", "-m", "u:nobody:r,o::r", self.folder], capture_output=True).returncode != 0:
            self.skipTest("no access lists here")
        self.write(os.path.join(self.results, "photo.webp"))
        self.place()
        saved = os.path.join(self.folder, "photo.webp")
        self.assertEqual(stat.S_IMODE(os.stat(saved).st_mode), 0o600)
        # Whatever the list names, nobody but the owner gets anything.
        acl = subprocess.run(["getfacl", "-cp", saved], capture_output=True, text=True).stdout
        for line in acl.splitlines():
            if line and not line.startswith(("user::", "mask::")):
                effective = line.split("#effective:")[-1] if "#effective:" in line else line.split(":")[2]
                self.assertEqual(effective.strip()[:3], "---", line)

    def test_a_taken_name_is_left_alone(self):
        self.write(os.path.join(self.results, "photo.webp"), b"new")
        theirs = self.write(os.path.join(self.folder, "photo.webp"), b"theirs")
        outcome = self.place()
        self.assertEqual(list(outcome["placed"].values()), [os.path.join(self.folder, "photo (2).webp")])
        self.assertEqual(self.read(theirs), b"theirs")

    def test_a_link_at_the_name_is_never_written_through(self):
        # To an existing file, and to one that doesn't exist yet.
        kept = self.write(os.path.join(self.tmp, "kept"), b"keep")
        self.write(os.path.join(self.results, "a.webp"), b"new")
        self.write(os.path.join(self.results, "b.webp"), b"new")
        os.symlink(kept, os.path.join(self.folder, "a.webp"))
        os.symlink(os.path.join(self.tmp, "planted"), os.path.join(self.folder, "b.webp"))
        outcome = self.place()
        self.assertEqual(sorted(os.path.basename(p) for p in outcome["placed"].values()), ["a (2).webp", "b (2).webp"])
        self.assertEqual(self.read(kept), b"keep")
        self.assertFalse(os.path.lexists(os.path.join(self.tmp, "planted")))

    def test_result_folders_are_saved_private_without_links(self):
        pages = os.path.join(self.results, "doc")
        os.mkdir(pages)
        self.write(os.path.join(pages, "p1.png"))
        os.symlink("/etc/passwd", os.path.join(pages, "link"))
        outcome = self.place()
        saved = os.path.join(self.folder, "doc")
        self.assertEqual(outcome["placed"], {pages: saved})
        self.assertEqual(stat.S_IMODE(os.stat(saved).st_mode), 0o700)
        self.assertEqual(os.listdir(saved), ["p1.png"])

    def test_a_folder_renamed_over_a_new_one_is_not_written_to(self):
        # Between making "doc" and opening it, someone renames one of this
        # user's folders over it: nothing is written into it.
        pages = os.path.join(self.results, "doc")
        os.mkdir(pages)
        self.write(os.path.join(pages, "p1.png"))
        mine = os.path.join(self.folder, "mine")
        os.mkdir(mine)
        self.write(os.path.join(mine, "keep.txt"), b"keep")
        real = os.mkdir

        def then_swap(name, mode=0o777, *, dir_fd=None):
            real(name, mode, dir_fd=dir_fd)
            if name == "doc" and dir_fd is not None:
                os.rename(mine, os.path.join(self.folder, "doc"))

        os.mkdir = then_swap
        try:
            outcome = self.place()
        finally:
            os.mkdir = real
        self.assertEqual(outcome, {"placed": {}, "failed": [pages]})
        self.assertEqual(os.listdir(os.path.join(self.folder, "doc")), ["keep.txt"])

    def test_folder_behind_someone_elses_link_gets_nothing(self):
        self.write(os.path.join(self.results, "photo.webp"))
        private = os.path.join(self.tmp, "private")
        os.mkdir(private)
        os.symlink(private, os.path.join(self.folder, "here"))
        outcome = self.place(os.path.join(self.folder, "here"))
        self.assertEqual(outcome["placed"], {})
        self.assertEqual(os.listdir(private), [])


if __name__ == "__main__":
    unittest.main()
