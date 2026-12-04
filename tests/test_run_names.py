"""board_slug / branch_name (src/aiset/run/names.py)."""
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
    TITLES = (
        "Crash when the roster is empty!",
        "İstanbul'da hata",
        "Ünïcode tïtle",
        "漢字のタイトル",
        "../../etc",
        "x.lock",
        "😀😀",
        "word " * 60,
    )

    def test_example(self):
        self.assertEqual(board_slug(123, "Crash when the roster is empty!"), "issue-123-crash-when-the-roster-is-empty")
        self.assertEqual(branch_name(123, "Crash when the roster is empty!"), "aiset/issue-123-crash-when-the-roster-is-empty")

    def test_unicode_is_normalized_to_ascii(self):
        self.assertEqual(board_slug(9, "Ünïcode tïtle"), "issue-9-unicode-title")
        self.assertEqual(branch_name(123, "İstanbul'da hata"), "aiset/issue-123-istanbul-da-hata")
        self.assertEqual(board_slug(7, "漢字のタイトル"), "issue-7")

    def test_non_decomposing_letters_are_folded(self):
        self.assertEqual(board_slug(3, "kırmızı"), "issue-3-kirmizi")
        self.assertEqual(board_slug(3, "Straße"), "issue-3-strasse")
        self.assertEqual(board_slug(3, "Ørsted Æble Đaka"), "issue-3-orsted-aeble-daka")

    def test_long_title_stays_within_max_len(self):
        for title in self.TITLES:
            with self.subTest(title=title):
                slug = board_slug(9, title)
                self.assertLessEqual(len(slug), 40)
                self.assertTrue(slug.startswith("issue-9"))

    def test_no_title_left(self):
        self.assertEqual(board_slug(5, "!!!"), "issue-5")
        self.assertEqual(board_slug(5, ""), "issue-5")

    def test_board_id_matches_task_id(self):
        for title in self.TITLES:
            with self.subTest(title=title):
                bid = "2026-10-29-" + board_slug(9, title)
                self.assertIsNotNone(re.fullmatch(core.TASK_ID, bid))
                self.assertFalse(re.search(r"\.\.|[~^:?*\[\\ ]|\.lock$", branch_name(9, title)))

    @unittest.skipUnless(shutil.which("git"), "git is not installed")
    def test_branch_names_are_valid_git_refs(self):
        for title in self.TITLES:
            branch = branch_name(9, title)
            with self.subTest(title=title, branch=branch):
                result = subprocess.run(
                    ["git", "check-ref-format", "--branch", branch],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)

    def test_length_capped_at_a_dash(self):  # integration check F8: the stub already keeps the max_len contract
        title = "Crash when the roster is empty and the office never starts again after that"
        self.assertEqual(board_slug(123, title), "issue-123-crash-when-the-roster-is-empty")
        self.assertLessEqual(len(branch_name(123, title)), 60)
        self.assertEqual(branch_name(123, title), "aiset/issue-123-crash-when-the-roster-is-empty-and-the")
        self.assertEqual(board_slug(5, "x" * 100), "issue-5")
        self.assertEqual(board_slug(123456789, "word " * 30, max_len=10), "issue-123456789")


if __name__ == "__main__":
    unittest.main()
