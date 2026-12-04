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

    def shared(self, name="shared", mode=0o777):
        folder = os.path.join(self.tmp, name)
        os.mkdir(folder)
        os.chmod(folder, mode)
        return folder

    def read(self, path):
        with open(path, "rb") as f:
            return f.read()

    def test_file_in_private_folder_is_used_where_it_is(self):
        photo = self.write(os.path.join(self.tmp, "photo.png"))
        os.chmod(photo, 0o640)
        result = self.run_check([photo])
        entry = result["files"][0]
        self.assertEqual((entry["path"], entry["use"], entry["ok"]), (photo, photo, True))
        st = os.stat(self.tmp)
        self.assertEqual(entry["folder"], [str(st.st_dev), str(st.st_ino)])
        self.assertEqual(entry["mode"], 0o640)
        self.assertFalse(result["staged"])
        self.assertEqual(result["results"], "")
        self.assertFalse(os.path.exists(self.staging))

    def test_folder_named_like_a_file_is_refused(self):
        folder = os.path.join(self.tmp, "photos.png")
        os.mkdir(folder)
        self.write(os.path.join(folder, "inside.png"))
        result = self.run_check([folder])
        self.assertFalse(result["files"][0]["ok"])

    def test_file_in_folder_anyone_can_write_is_copied(self):
        shared = self.shared()
        photo = self.write(os.path.join(shared, "photo.png"), b"the chosen file")
        result = self.run_check([photo])
        entry = result["files"][0]
        self.assertTrue(entry["ok"])
        self.assertTrue(result["staged"])
        self.assertNotEqual(entry["use"], photo)
        self.assertTrue(entry["use"].startswith(self.staging + "/"))
        self.assertEqual(os.path.basename(entry["use"]), "photo.png")
        self.assertEqual(self.read(entry["use"]), b"the chosen file")
        self.assertEqual(stat.S_IMODE(os.stat(self.staging).st_mode), 0o700)
        # Results go to a private folder of the run, not to the shared one.
        self.assertEqual(result["results"], os.path.join(self.staging, "out"))
        self.assertEqual(stat.S_IMODE(os.stat(result["results"]).st_mode), 0o700)
        st = os.stat(shared)
        self.assertEqual(entry["folder"], [str(st.st_dev), str(st.st_ino)])

    def test_own_file_in_sticky_shared_folder_is_used_where_it_is(self):
        sticky = self.shared("sticky", 0o1777)
        photo = self.write(os.path.join(sticky, "photo.png"))
        result = self.run_check([photo])
        self.assertTrue(result["files"][0]["ok"])
        self.assertFalse(result["staged"])

    def test_link_in_shared_folder_to_a_private_file_is_refused(self):
        # The review's case: someone who can write to the folder replaces the
        # picked file with a link to a file only this user can read.
        secret = self.write(os.path.join(self.tmp, "secret.txt"), b"private")
        os.chmod(secret, 0o600)
        shared = self.shared()
        picked = os.path.join(shared, "photo.png")
        os.symlink(secret, picked)
        result = self.run_check([picked])
        self.assertFalse(result["files"][0]["ok"])
        self.assertFalse(os.path.exists(self.staging))

    def test_link_folder_in_shared_folder_is_refused(self):
        # The same through a folder on the way: shared/photos -> a private folder.
        private = os.path.join(self.tmp, "private")
        os.mkdir(private)
        self.write(os.path.join(private, "photo.png"), b"private")
        shared = self.shared()
        os.symlink(private, os.path.join(shared, "photos"))
        result = self.run_check([os.path.join(shared, "photos", "photo.png")])
        self.assertFalse(result["files"][0]["ok"])

    def test_link_chain_through_shared_folder_is_refused(self):
        # chosen.png -> shared/hop -> photo.png: the middle link could be anyone's.
        shared = self.shared()
        photo = self.write(os.path.join(self.tmp, "photo.png"))
        os.symlink(photo, os.path.join(shared, "hop"))
        chosen = os.path.join(self.tmp, "chosen.png")
        os.symlink(os.path.join(shared, "hop"), chosen)
        self.assertFalse(self.run_check([chosen])["files"][0]["ok"])

    def test_own_link_in_sticky_folder_is_followed(self):
        sticky = self.shared("sticky", 0o1777)
        photo = self.write(os.path.join(self.tmp, "photo.png"), b"mine")
        link = os.path.join(sticky, "link.png")
        os.symlink(photo, link)
        entry = self.run_check([link])["files"][0]
        self.assertTrue(entry["ok"])
        self.assertEqual(self.read(entry["use"]), b"mine")

    def test_private_link_to_shared_file_is_copied(self):
        shared = self.shared()
        target = self.write(os.path.join(shared, "photo.png"), b"shared photo")
        link = os.path.join(self.tmp, "link.png")
        os.symlink(target, link)
        result = self.run_check([link])
        entry = result["files"][0]
        self.assertTrue(entry["ok"])
        self.assertEqual(self.read(entry["use"]), b"shared photo")
        # Results go beside the link, as chosen.
        self.assertEqual(entry["dir"], self.tmp)
        st = os.stat(self.tmp)
        self.assertEqual(entry["folder"], [str(st.st_dev), str(st.st_ino)])

    def test_link_to_another_folder_reports_the_links_folder(self):
        # link.png -> photos/photo.png: results go beside the link, as chosen;
        # the folder path and its identity agree, so placing finds it.
        photos = os.path.join(self.tmp, "photos")
        os.mkdir(photos)
        self.write(os.path.join(photos, "photo.png"))
        link = os.path.join(self.tmp, "link.png")
        os.symlink("photos/photo.png", link)
        entry = self.run_check([link])["files"][0]
        self.assertTrue(entry["ok"])
        self.assertEqual(entry["dir"], self.tmp)
        st = os.stat(self.tmp)
        self.assertEqual(entry["folder"], [str(st.st_dev), str(st.st_ino)])

    def test_results_of_a_linked_file_are_placed_beside_the_link(self):
        # End to end: check, then place where the check said.
        photos = os.path.join(self.tmp, "photos")
        os.mkdir(photos)
        self.write(os.path.join(photos, "photo.png"))
        link = os.path.join(self.tmp, "link.png")
        os.symlink(os.path.join(photos, "photo.png"), link)
        result = self.run_check([link])
        entry = result["files"][0]
        self.write(os.path.join(result["results"], "link.webp"), b"converted")
        device, inode = (int(n) for n in entry["folder"])
        outcome = check_files.place(result["results"], entry["dir"], device, inode, entry["mode"], self.uid, top=self.tmp)
        self.assertFalse(outcome["folderChanged"])
        self.assertEqual(list(outcome["placed"].values()), [os.path.join(self.tmp, "link.webp")])

    def test_file_in_a_linked_folder_reports_the_resolved_folder(self):
        # ~/Pictures -> elsewhere/pictures (a link nobody else could make):
        # the folder is named as it really is, so placing never follows the link.
        real = os.path.join(self.tmp, "elsewhere", "pictures")
        os.makedirs(real)
        self.write(os.path.join(real, "photo.png"))
        os.symlink(real, os.path.join(self.tmp, "Pictures"))
        entry = self.run_check([os.path.join(self.tmp, "Pictures", "photo.png")])["files"][0]
        self.assertTrue(entry["ok"])
        self.assertEqual(entry["dir"], real)

    def test_link_inside_private_folder_is_copied(self):
        target = self.write(os.path.join(self.tmp, "photo.png"), b"photo")
        link = os.path.join(self.tmp, "link.png")
        os.symlink("photo.png", link)
        entry = self.run_check([link])["files"][0]
        self.assertTrue(entry["ok"])
        self.assertTrue(entry["use"].startswith(self.staging + "/"))
        self.assertEqual(self.read(entry["use"]), b"photo")

    def test_link_loop_is_refused(self):
        os.symlink("b.png", os.path.join(self.tmp, "a.png"))
        os.symlink("a.png", os.path.join(self.tmp, "b.png"))
        self.assertFalse(self.run_check([os.path.join(self.tmp, "a.png")])["files"][0]["ok"])

    def test_pipe_in_shared_folder_is_refused_without_waiting(self):
        shared = self.shared()
        pipe = os.path.join(shared, "photo.png")
        os.mkfifo(pipe)
        self.assertFalse(self.run_check([pipe])["files"][0]["ok"])

    def test_group_writable_folder_is_copied(self):
        group = self.shared("group", 0o770)
        photo = self.write(os.path.join(group, "photo.png"))
        self.assertNotEqual(self.run_check([photo])["files"][0]["use"], photo)

    def test_dot_dot_in_path_is_copied_not_trusted(self):
        sub = os.path.join(self.tmp, "sub")
        os.mkdir(sub)
        self.write(os.path.join(self.tmp, "photo.png"), b"up")
        entry = self.run_check([os.path.join(sub, "..", "photo.png")])["files"][0]
        self.assertTrue(entry["ok"])
        self.assertTrue(entry["use"].startswith(self.staging + "/"))
        self.assertEqual(self.read(entry["use"]), b"up")

    def test_copy_that_cannot_be_written_is_a_staging_failure(self):
        shared = self.shared()
        photo = self.write(os.path.join(shared, "photo.png"))
        blocked = os.path.join(self.tmp, "blocked")
        os.mkdir(blocked, 0o500)
        self.staging = os.path.join(blocked, "staging")
        result = self.run_check([photo])
        self.assertFalse(result["files"][0]["ok"])
        self.assertTrue(result["stagingFailed"])
        self.assertEqual(result["results"], "")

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

    def test_folder_is_bound_to_the_walk_that_opened_the_file(self):
        # shared/private/photo.png: someone renames "private" away and puts
        # their own folder there right after the file is opened. The folder
        # reported is still the one the file was opened from, so placing
        # into the replacement is refused.
        shared = self.shared()
        private = os.path.join(shared, "private")
        os.mkdir(private, 0o700)
        photo = self.write(os.path.join(private, "photo.png"))
        real = check_files.walk

        def then_swap(*args, **kwargs):
            walked = real(*args, **kwargs)
            if not os.path.exists(private + ".old"):
                os.rename(private, private + ".old")
                os.mkdir(private, 0o777)
            return walked

        check_files.walk = then_swap
        try:
            result = self.run_check([photo])
        finally:
            check_files.walk = real
        entry = result["files"][0]
        self.assertTrue(entry["ok"])
        st = os.stat(private + ".old")
        self.assertEqual(entry["folder"], [str(st.st_dev), str(st.st_ino)])
        self.write(os.path.join(result["results"], "photo.webp"), b"converted")
        device, inode = (int(n) for n in entry["folder"])
        outcome = check_files.place(result["results"], entry["dir"], device, inode, entry["mode"], self.uid, top=self.tmp)
        self.assertTrue(outcome["folderChanged"])
        self.assertEqual(os.listdir(private), [])

    def test_copy_comes_from_the_checked_handle(self):
        # Once checked, the file is copied from the handle the check opened:
        # swapping the name afterwards changes nothing.
        shared = self.shared()
        photo = self.write(os.path.join(shared, "photo.png"), b"checked")
        walked = check_files.walk(photo, self.uid, self.tmp)
        try:
            self.assertFalse(walked.trusted)
            os.rename(photo, os.path.join(shared, "old.png"))
            self.write(photo, b"swapped in")
            copy = check_files.stage(walked.fd, "photo.png", self.staging, 0)
        finally:
            walked.close()
        self.assertEqual(self.read(copy), b"checked")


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
        st = os.stat(self.folder)
        self.identity = (st.st_dev, st.st_ino)
        self.old_umask = os.umask(0o022)

    def tearDown(self):
        os.umask(self.old_umask)
        import shutil
        shutil.rmtree(self.tmp)

    def write(self, path, data=b"result"):
        with open(path, "wb") as f:
            f.write(data)
        return path

    def place(self, mode=0o644, folder=None):
        return check_files.place(self.results, folder or self.folder, *self.identity, mode, self.uid, top=self.tmp)

    def test_results_are_copied_with_no_more_permission_than_the_input(self):
        self.write(os.path.join(self.results, "photo.webp"))
        outcome = self.place(mode=0o600)
        placed = os.path.join(self.folder, "photo.webp")
        self.assertEqual(outcome["placed"], {os.path.join(self.results, "photo.webp"): placed})
        self.assertEqual(outcome["failed"], [])
        self.assertEqual(stat.S_IMODE(os.stat(placed).st_mode), 0o600)
        with open(placed, "rb") as f:
            self.assertEqual(f.read(), b"result")

    def test_a_taken_name_gets_a_number_and_is_left_alone(self):
        self.write(os.path.join(self.results, "photo.webp"), b"new")
        self.write(os.path.join(self.folder, "photo.webp"), b"theirs")
        outcome = self.place()
        self.assertEqual(list(outcome["placed"].values()), [os.path.join(self.folder, "photo (2).webp")])
        with open(os.path.join(self.folder, "photo.webp"), "rb") as f:
            self.assertEqual(f.read(), b"theirs")

    def test_a_link_left_at_the_name_is_not_written_through(self):
        target = self.write(os.path.join(self.tmp, "bashrc"), b"keep")
        self.write(os.path.join(self.results, "photo.webp"), b"new")
        os.symlink(target, os.path.join(self.folder, "photo.webp"))
        outcome = self.place()
        self.assertEqual(list(outcome["placed"].values()), [os.path.join(self.folder, "photo (2).webp")])
        with open(target, "rb") as f:
            self.assertEqual(f.read(), b"keep")

    def test_result_folders_are_copied_with_matching_bits(self):
        pages = os.path.join(self.results, "doc")
        os.mkdir(pages)
        self.write(os.path.join(pages, "p1.png"))
        os.symlink("/etc/passwd", os.path.join(pages, "link"))
        outcome = self.place(mode=0o640)
        placed = os.path.join(self.folder, "doc")
        self.assertEqual(outcome["placed"], {pages: placed})
        self.assertEqual(stat.S_IMODE(os.stat(placed).st_mode), 0o750)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.join(placed, "p1.png")).st_mode), 0o640)
        # A link a converter left is not carried over.
        self.assertFalse(os.path.lexists(os.path.join(placed, "link")))

    def test_a_folder_that_fails_halfway_is_removed(self):
        pages = os.path.join(self.results, "doc")
        os.mkdir(pages)
        self.write(os.path.join(pages, "p1.png"))
        self.write(os.path.join(pages, "p2.png"))
        os.mkdir(os.path.join(pages, "sub"))
        self.write(os.path.join(pages, "sub", "p3.png"))
        real = check_files.place_file
        copied = []

        def full_disk(source, dest_fd, name, mode):
            if copied:
                raise OSError(28, "No space left on device")
            copied.append(name)
            return real(source, dest_fd, name, mode)

        check_files.place_file = full_disk
        try:
            outcome = self.place()
        finally:
            check_files.place_file = real
        self.assertEqual(copied, ["p1.png"])
        self.assertEqual(outcome["failed"], [pages])
        self.assertEqual(outcome["placed"], {})
        # Nothing half done beside the original, and the next try gets the plain name.
        self.assertEqual(os.listdir(self.folder), [])
        self.assertEqual(list(self.place()["placed"].values()), [os.path.join(self.folder, "doc")])

    def test_a_folder_renamed_over_a_new_one_is_left_alone(self):
        # Between making "doc" and opening it, someone renames one of this
        # user's folders over it. Nothing is written into it, and nothing
        # in it is removed.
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
        self.assertEqual(outcome["placed"], {})
        self.assertEqual(outcome["failed"], [pages])
        self.assertEqual(os.listdir(os.path.join(self.folder, "doc")), ["keep.txt"])

    def test_a_file_that_fails_to_copy_leaves_nothing(self):
        # Written without a name, named only once complete.
        self.write(os.path.join(self.results, "photo.webp"), b"x" * 10)
        real = check_files.copy_all

        def full_disk(src, out):
            os.write(out, b"half")
            raise OSError(28, "No space left on device")

        check_files.copy_all = full_disk
        try:
            outcome = self.place()
        finally:
            check_files.copy_all = real
        self.assertEqual(outcome["failed"], [os.path.join(self.results, "photo.webp")])
        self.assertEqual(os.listdir(self.folder), [])

    def test_a_folder_that_changed_gets_nothing(self):
        self.write(os.path.join(self.results, "photo.webp"))
        os.rename(self.folder, self.folder + ".old")
        os.mkdir(self.folder)
        outcome = self.place()
        self.assertTrue(outcome["folderChanged"])
        self.assertEqual(outcome["placed"], {})
        self.assertEqual(os.listdir(self.folder), [])

    def test_a_folder_swapped_for_a_link_gets_nothing(self):
        # Even to the very same folder: a link there could be anyone's.
        self.write(os.path.join(self.results, "photo.webp"))
        outer = os.path.join(self.tmp, "outer")
        os.mkdir(outer)
        os.chmod(outer, 0o777)
        os.symlink(self.folder, os.path.join(outer, "here"))
        outcome = self.place(folder=os.path.join(outer, "here"))
        self.assertTrue(outcome["folderChanged"])
        self.assertEqual(os.listdir(self.folder), [])


if __name__ == "__main__":
    unittest.main()
