"""A default Ubuntu user may have a group-writable umask."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from stopline.drill import new_run_directory


@unittest.skipUnless(os.name == "posix", "live shifts require Linux")
class PrivateState(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.root = self.home / ".stopline"
        self.enterContext(patch.object(Path, "home", return_value=self.home))

    def test_first_start_and_repeat_with_ubuntu_umask(self):
        current = os.umask(0o002)
        try:
            first = new_run_directory()
            second = new_run_directory()
        finally:
            os.umask(current)
        self.assertEqual(first.parent, self.root)
        self.assertNotEqual(first, second)
        for p in (self.root, first, second):
            self.assertEqual(p.stat().st_mode & 0o777, 0o700)

    def test_does_not_use_or_modify_existing_group_writable_directory(self):
        self.root.mkdir()
        self.root.chmod(0o775)
        with self.assertRaises(PermissionError):
            new_run_directory()
        self.assertEqual(self.root.stat().st_mode & 0o777, 0o775)
        self.assertFalse(list(self.root.iterdir()))

    def test_does_not_follow_symlink_for_state(self):
        elsewhere = self.home / "elsewhere"
        elsewhere.mkdir(mode=0o700)
        self.root.symlink_to(elsewhere, target_is_directory=True)
        with self.assertRaises(PermissionError):
            new_run_directory()
        self.assertFalse(list(elsewhere.iterdir()))
