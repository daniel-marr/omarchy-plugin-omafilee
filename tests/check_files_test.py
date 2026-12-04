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

    def trusted(self, path):
        # The temporary folder's own ancestors are outside the test's control;
        # check only from the private folder down.
        relative = os.path.relpath(path, self.tmp)
        directory = self.tmp
        for part in relative.split("/"):
            if not check_files.only_trusted_can_change(directory, part, self.uid):
                return False
            directory = os.path.join(directory, part)
        return True

    def run_check(self, paths):
        original = check_files.stays_put
        check_files.stays_put = lambda path, uid: self.trusted(os.path.abspath(path)) and self.trusted(os.path.realpath(path))
        try:
            return check_files.check(self.staging, paths, self.uid)
        finally:
            check_files.stays_put = original

    def test_file_in_private_folder_is_used_where_it_is(self):
        photo = self.write(os.path.join(self.tmp, "photo.png"))
        result = self.run_check([photo])
        self.assertEqual(result["files"], [{"path": photo, "use": photo, "ok": True}])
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

    def test_own_file_in_sticky_shared_folder_is_used_where_it_is(self):
        sticky = os.path.join(self.tmp, "sticky")
        os.mkdir(sticky)
        os.chmod(sticky, 0o1777)
        photo = self.write(os.path.join(sticky, "photo.png"))
        self.assertTrue(self.run_check([photo])["files"][0]["ok"])
        self.assertFalse(self.run_check([photo])["staged"])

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

    def test_missing_and_relative_paths_are_refused(self):
        result = self.run_check([os.path.join(self.tmp, "gone.png"), "relative.png"])
        self.assertEqual([f["ok"] for f in result["files"]], [False, False])

    def test_stage_refuses_what_is_not_a_regular_file_when_opened(self):
        # Checked through the open handle: a folder swapped in is never copied.
        folder = os.path.join(self.tmp, "folder.png")
        os.mkdir(folder)
        os.makedirs(self.staging, 0o700)
        self.assertIsNone(check_files.stage(folder, self.staging, 0))
        self.assertEqual(os.listdir(self.staging), [])

if __name__ == "__main__":
    unittest.main()
