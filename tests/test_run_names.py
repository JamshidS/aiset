"""P8 board_slug / branch_name (src/aiset/run/names.py): NFKD folding, length cuts, task-id and git ref rules."""
import os
import re
import shutil
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from aiset import core  # noqa: E402
from aiset.run.names import board_slug, branch_name  # noqa: E402


class NamesTest(unittest.TestCase):
    def test_unicode_examples(self):
        self.assertEqual(branch_name(123, "İstanbul'da hata"), "aiset/issue-123-istanbul-da-hata")
        self.assertEqual(board_slug(123, "İstanbul'da hata"), "issue-123-istanbul-da-hata")
        self.assertEqual(board_slug(7, "漢字のタイトル"), "issue-7")
        self.assertEqual(board_slug(7, "Ünïcode tïtle"), "issue-7-unicode-title")

    def test_odd_titles(self):
        self.assertEqual(board_slug(3, "../../etc"), "issue-3-etc")
        self.assertEqual(branch_name(3, "../../etc"), "aiset/issue-3-etc")
        self.assertEqual(board_slug(4, "x.lock"), "issue-4-x-lock")
        self.assertEqual(branch_name(4, "x.lock"), "aiset/issue-4-x-lock")
        self.assertEqual(board_slug(5, "🚀🔥 ✨"), "issue-5")
        self.assertEqual(branch_name(5, "🚀🔥 ✨"), "aiset/issue-5")

    def test_long_title_stays_within_limits(self):
        title = "word " * 60  # 300 characters
        slug = board_slug(42, title)
        self.assertLessEqual(len(slug), 40)
        self.assertTrue(slug.startswith("issue-42-word"))
        self.assertFalse(slug.endswith("-"))
        name = branch_name(42, title)
        self.assertLessEqual(len(name), 60)
        self.assertTrue(name.startswith("aiset/issue-42-word"))

    def test_task_id_and_git_ref_for_all_cases(self):
        titles = [
            "Crash when the roster is empty!",
            "İstanbul'da hata",
            "漢字のタイトル",
            "../../etc",
            "x.lock",
            "🚀🔥",
            "word " * 60,
            "",
        ]
        for title in titles:
            with self.subTest(title=title[:30]):
                bid = "2026-10-29-" + board_slug(123, title)
                self.assertIsNotNone(re.fullmatch(core.TASK_ID, bid))
                self.assertIsNone(re.search(r"\.\.|[~^:?*\[\ ]|\.lock$|@\{", branch_name(123, title)))

    def test_branch_names_are_valid_git_refs(self):
        git = shutil.which("git")
        if git is None:
            self.skipTest("git is not installed")
        titles = [
            "Crash when the roster is empty!",
            "İstanbul'da hata",
            "漢字のタイトル",
            "../../etc",
            "x.lock",
            "🚀🔥",
            "word " * 60,
            "",
        ]
        for title in titles:
            name = branch_name(123, title)
            with self.subTest(branch=name):
                result = subprocess.run([git, "check-ref-format", "--branch", name],
                                        stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

    def test_example(self):
        self.assertEqual(board_slug(123, "Crash when the roster is empty!"), "issue-123-crash-when-the-roster-is-empty")
        self.assertEqual(branch_name(123, "Crash when the roster is empty!"), "aiset/issue-123-crash-when-the-roster-is-empty")

    def test_no_title_left(self):
        self.assertEqual(board_slug(5, "!!!"), "issue-5")
        self.assertEqual(board_slug(5, ""), "issue-5")

    def test_board_id_matches_task_id(self):
        for title in ("fix: login ../../etc", "x.lock", "Ünïcode tïtle"):
            bid = "2026-10-29-" + board_slug(9, title)
            self.assertRegex(bid, "^" + core.TASK_ID + "$")
            self.assertFalse(re.search(r"\.\.|[~^:?*\[\\ ]|\.lock$", branch_name(9, title)), title)

    def test_length_capped_at_a_dash(self):  # integration check F8: the stub already keeps the max_len contract
        title = "Crash when the roster is empty and the office never starts again after that"
        self.assertEqual(board_slug(123, title), "issue-123-crash-when-the-roster-is-empty")
        self.assertLessEqual(len(branch_name(123, title)), 60)
        self.assertEqual(branch_name(123, title), "aiset/issue-123-crash-when-the-roster-is-empty-and-the")
        self.assertEqual(board_slug(5, "x" * 100), "issue-5")
        self.assertEqual(board_slug(123456789, "word " * 30, max_len=10), "issue-123456789")


if __name__ == "__main__":
    unittest.main()
