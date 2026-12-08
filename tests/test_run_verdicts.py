"""P3 parse_verdicts (src/aiset/run/verdicts.py): AC-n verdicts from handoffs and tester reports (#115)."""
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from aiset.run.datatypes import Verdict  # noqa: E402
from aiset.run.verdicts import parse_verdicts  # noqa: E402


def one(line, known=("AC-1",)):
    """The verdict for AC-1 of a one-line doc, or None."""
    return parse_verdicts([("d", line)], known).get("AC-1")


class ParseVerdictsTest(unittest.TestCase):
    def test_later_wins_and_unknown_ignored(self):
        out = parse_verdicts([("handoff/root.md", "AC-1: fail\nAC-2: pass"),
                              ("handoff/tester.md", "AC-1: pass\nAC-9: pass")], known=["AC-1", "AC-2"])
        self.assertEqual(out, {"AC-1": Verdict("AC-1", "pass", "", "handoff/tester.md", 1),
                               "AC-2": Verdict("AC-2", "pass", "", "handoff/root.md", 2)})

    def test_empty(self):
        self.assertEqual(parse_verdicts([], ["AC-1"]), {})
        self.assertEqual(parse_verdicts([("a", "")], ["AC-1"]), {})

    def test_issue_example(self):
        out = parse_verdicts([("handoff/root.md", "AC-1: done · run/ac.py:10-40\nAC-2: not mine"),
                              ("handoff/tester.md",
                               "- AC-1: pass · python -m unittest tests.test_run_ac\nAC-9: pass")],
                             known=["AC-1", "AC-2"])
        self.assertEqual(out, {
            "AC-1": Verdict("AC-1", "pass", "python -m unittest tests.test_run_ac", "handoff/tester.md", 1),
            "AC-2": Verdict("AC-2", "not-mine", "", "handoff/root.md", 2)})

    def test_grammar_variants(self):
        self.assertEqual(one("AC-1 : PASS"), Verdict("AC-1", "pass", "", "d", 1))
        self.assertEqual(one("**AC-1**: fail - reason"), Verdict("AC-1", "fail", "reason", "d", 1))
        self.assertEqual(one("* AC-1: untested — no device"), Verdict("AC-1", "untested", "no device", "d", 1))
        self.assertEqual(one("- **AC-1**: Blocked – waiting on API"),
                         Verdict("AC-1", "blocked", "waiting on API", "d", 1))
        self.assertEqual(one("  AC-1: done: core.py:12"), Verdict("AC-1", "done", "core.py:12", "d", 1))
        self.assertEqual(one("ac-1: pass"), Verdict("AC-1", "pass", "", "d", 1))

    def test_all_statuses(self):
        for word, status in [("pass", "pass"), ("fail", "fail"), ("done", "done"), ("untested", "untested"),
                             ("blocked", "blocked"), ("not mine", "not-mine"), ("not-mine", "not-mine"),
                             ("Not  Mine", "not-mine"), ("NOT-MINE", "not-mine")]:
            with self.subTest(word=word):
                self.assertEqual(one(f"AC-1: {word}").status, status)

    def test_not_a_verdict(self):
        for line in ["AC-1: passed", "AC-1: passing · x", "AC-1: pass-through", "AC-1: notmine",
                     "AC-1: pass because it works", "AC-1 pass", "AC-1: ok", "see AC-1: pass",
                     "**AC-1: pass", "+ AC-1: pass", "AC-1:", "AC-: pass"]:
            with self.subTest(line=line):
                self.assertIsNone(one(line))

    def test_leading_zeros(self):
        self.assertEqual(one("AC-01: pass"), Verdict("AC-1", "pass", "", "d", 1))
        self.assertEqual(parse_verdicts([("d", "AC-1: pass")], ["AC-001"]),
                         {"AC-1": Verdict("AC-1", "pass", "", "d", 1)})

    def test_fenced_blocks_ignored(self):
        text = "\n".join(["AC-1: fail", "```", "AC-1: pass", "```", "~~~~md", "AC-1: done", "~~~", "AC-1: pass",
                          "~~~~", "AC-2: pass"])
        out = parse_verdicts([("d", text)], ["AC-1", "AC-2"])
        self.assertEqual(out, {"AC-1": Verdict("AC-1", "fail", "", "d", 1),
                               "AC-2": Verdict("AC-2", "pass", "", "d", 10)})

    def test_fence_closes_per_doc(self):
        out = parse_verdicts([("a", "```\nAC-1: fail"), ("b", "AC-1: pass")], ["AC-1"])
        self.assertEqual(out, {"AC-1": Verdict("AC-1", "pass", "", "b", 1)})

    def test_not_mine_from_another_doc_does_not_replace(self):
        out = parse_verdicts([("handoff/a.md", "AC-1: done · x.py:1"), ("handoff/b.md", "AC-1: not mine")],
                             ["AC-1"])
        self.assertEqual(out, {"AC-1": Verdict("AC-1", "done", "x.py:1", "handoff/a.md", 1)})

    def test_not_mine_in_same_doc_replaces(self):
        out = parse_verdicts([("handoff/a.md", "AC-1: done\nAC-1: not mine · moved to b")], ["AC-1"])
        self.assertEqual(out, {"AC-1": Verdict("AC-1", "not-mine", "moved to b", "handoff/a.md", 2)})

    def test_verdict_after_not_mine_replaces(self):
        out = parse_verdicts([("a", "AC-1: not mine"), ("b", "AC-1: fail")], ["AC-1"])
        self.assertEqual(out["AC-1"].status, "fail")

    def test_empty_known_and_none_text(self):
        self.assertEqual(parse_verdicts([("a", "AC-1: pass")], []), {})
        self.assertEqual(parse_verdicts([("a", None)], ["AC-1"]), {})
        self.assertEqual(parse_verdicts([("a", "AC-1: pass")], ["nonsense"]), {})

    def test_crlf(self):
        out = parse_verdicts([("d", "x\r\nAC-1: pass · a b\r\n")], ["AC-1"])
        self.assertEqual(out, {"AC-1": Verdict("AC-1", "pass", "a b", "d", 2)})

    def test_long_lines_are_linear(self):
        n = 65536
        lines = [" " * n, "AC-1: " + " " * n + "x", "*" * n, "AC-1: pass" + " -" * (n // 2), "`" * n]
        start = time.perf_counter()
        out = parse_verdicts([("d", "\n".join(lines))], ["AC-1"])
        self.assertLess(time.perf_counter() - start, 1.0)
        self.assertEqual(out["AC-1"].line, 4)


if __name__ == "__main__":
    unittest.main()
