"""P4 parse_claims / count_claims (src/aiset/run/claims.py): labels anywhere, evidence, code skipped."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from aiset.run.claims import count_claims, parse_claims  # noqa: E402
from aiset.run.datatypes import Claim  # noqa: E402


class ClaimsTest(unittest.TestCase):
    def test_line_start_labels(self):
        text = "[V] The office needs no change.\n[S] Hooks apply to subagents.\nnot a `[V]` claim here\n[?] Empty roster file."
        self.assertEqual(parse_claims(text), [Claim("V", "The office needs no change.", "", 1),
                                              Claim("S", "Hooks apply to subagents.", "", 2),
                                              Claim("?", "Empty roster file.", "", 4)])

    def test_counts_have_all_keys(self):
        self.assertEqual(count_claims(""), {"V": 0, "S": 0, "?": 0})
        self.assertEqual(count_claims("[S] a\n[S] b\n[v] lowercase is not a label"), {"V": 0, "S": 2, "?": 0})

    def test_issue_example(self):
        text = "- The office needs no change [V core.py:117-118].\n- Hooks apply to subagents [S].\n`[V]` in code"
        self.assertEqual(parse_claims(text), [Claim("V", "The office needs no change.", "core.py:117-118", 1),
                                              Claim("S", "Hooks apply to subagents.", "", 2)])
        self.assertEqual(count_claims("- a [V]\n- b [?]"), {"V": 1, "S": 0, "?": 1})

    def test_two_labels_one_line(self):
        self.assertEqual(parse_claims("1. Both hold [V a.py:1] and [S maybe]."),
                         [Claim("V", "Both hold and.", "a.py:1", 1), Claim("S", "Both hold and.", "maybe", 1)])

    def test_table_cell(self):
        self.assertEqual(parse_claims("| a | ok [V x.py:2] |\n|---|---|"), [Claim("V", "| a | ok |", "x.py:2", 1)])

    def test_not_labels(self):
        text = "[V](https://x)\n- [x] done\n- [ ] todo\n`[S]` code\n```\n[V] fenced\n```\n~~~\n[S] tilde\n~~~\n[v] lower"
        self.assertEqual(parse_claims(text), [])
        self.assertEqual(parse_claims("```\n[V] a\n```\n[?] after"), [Claim("?", "after", "", 4)])

    def test_nested_brackets_crlf_empty(self):
        self.assertEqual(parse_claims("Cite [V see [1]]."), [Claim("V", "Cite.", "see [1]", 1)])
        self.assertEqual(parse_claims("- a [V]\r\n- b [S x]\r\n"),
                         [Claim("V", "a", "", 1), Claim("S", "b", "x", 2)])
        self.assertEqual(parse_claims(""), [])
        self.assertEqual(parse_claims(None), [])

    def test_inline_span_not_fence(self):
        self.assertEqual(parse_claims("```x``` [V] a\n[S] b"), [Claim("V", "```x``` a", "", 1), Claim("S", "b", "", 2)])

    def test_fence_close_needs_same_char_and_length(self):
        self.assertEqual(parse_claims("````\n```\n[V] in\n````\n[S] out"), [Claim("S", "out", "", 5)])
        self.assertEqual(parse_claims("~~~~\n~~~\n[V] in\n~~~~\n[S] out"), [Claim("S", "out", "", 5)])
        self.assertEqual(parse_claims("```\n~~~\n[V] in\n```\n[S] out"), [Claim("S", "out", "", 5)])

    def test_reference_link_not_label(self):
        self.assertEqual(parse_claims("x [V][1]"), [])
        self.assertEqual([c.label for c in parse_claims("[V][S]")], ["V", "S"])

    def test_ordered_marker_paren(self):
        self.assertEqual(parse_claims("10) x [S]"), [Claim("S", "x", "", 1)])

    def test_list_nested_fence(self):
        text = "1. step\n    ```\n    [V] in code\n    ```\n2. after [S]"
        self.assertEqual(parse_claims(text), [Claim("S", "after", "", 5)])


if __name__ == "__main__":
    unittest.main()
