"""P2 extract_ac (src/aiset/run/ac.py). The stub reads task-list lines only; add interfaces.md "P2" (AC-n lines,
sections, fences and HTML comments skipped, max_len) when you replace it."""
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from aiset.run.ac import extract_ac  # noqa: E402
from aiset.run.datatypes import AcItem, AcResult  # noqa: E402


class ExtractAcTest(unittest.TestCase):
    def test_task_list(self):
        r = extract_ac("Crash.\n\n- [ ] `aiset` starts with 0 members\n- [x] a test covers it\n")
        self.assertEqual(r, AcResult((AcItem("AC-1", "`aiset` starts with 0 members", 3),
                                      AcItem("AC-2", "a test covers it", 4)), "tasklist", 0))

    def test_none(self):
        self.assertEqual(extract_ac(""), AcResult((), "none", 0))
        self.assertEqual(extract_ac("just prose"), AcResult((), "none", 0))

    def test_max_items(self):
        r = extract_ac("".join(f"- [ ] item {i}\n" for i in range(25)))
        self.assertEqual((len(r.items), r.dropped, r.items[-1].id), (20, 5, "AC-20"))

    # --- skipping hidden text ---
    def test_fence_heading_ignored(self):
        body = "```\n## Acceptance criteria\n- item\n```\ntext"
        self.assertEqual(extract_ac(body), AcResult((), "none", 0))
        r = extract_ac("~~~md\n- [ ] a\n~~~\n- [ ] b")
        self.assertEqual(r.items, (AcItem("AC-1", "b", 4),))

    def test_fence_rules(self):
        # inline code is not a fence; a shorter fence does not close; closing needs nothing after it; any indent
        self.assertEqual(extract_ac("```x```\n- [ ] a").items, (AcItem("AC-1", "a", 2),))
        self.assertEqual(extract_ac("````\n```\n- [ ] a\n````\n- [ ] b").items, (AcItem("AC-1", "b", 5),))
        self.assertEqual(extract_ac("```\n```x\n- [ ] a\n```\n- [ ] b").items, (AcItem("AC-1", "b", 5),))
        self.assertEqual(extract_ac("  ```\n- [ ] a\n  ```\n- [ ] b").items, (AcItem("AC-1", "b", 4),))

    def test_html_comment_hidden(self):
        self.assertEqual(extract_ac("<!-- - [ ] hidden criterion -->"), AcResult((), "none", 0))
        r = extract_ac("<!--\n- [ ] hidden\n-->\n- [ ] shown <!-- x --> here")
        self.assertEqual(r.items, (AcItem("AC-1", "shown here", 4),))
        self.assertEqual(extract_ac("- [ ] a <!-- start\n- [ ] b\n--> tail").items, (AcItem("AC-1", "a", 1),))

    # --- rule ac-lines ---
    def test_ac_lines_keep_ids(self):
        r = extract_ac("AC-1: first\n- AC-3: third\n**AC-2**: second\n1. **AC-4:** fourth\n- [ ] ignored")
        self.assertEqual(r, AcResult((AcItem("AC-1", "first", 1), AcItem("AC-3", "third", 2),
                                      AcItem("AC-2", "second", 3), AcItem("AC-4", "fourth", 4)), "ac-lines", 0))

    def test_ac_lines_repeated_id_keeps_first(self):
        r = extract_ac("AC-1: one\nAC-1: again\nAC-2:   two   words")
        self.assertEqual(r.items, (AcItem("AC-1", "one", 1), AcItem("AC-2", "two words", 3)))

    def test_ac_lines_limits(self):
        r = extract_ac("".join(f"AC-{i}: x\n" for i in range(1, 4)), max_items=2)
        self.assertEqual((len(r.items), r.dropped, r.rule), (2, 1, "ac-lines"))
        self.assertEqual(extract_ac("AC-1: " + "y" * 20, max_len=10).items[0].text, "y" * 9 + "…")

    def test_negative_max_items_is_zero(self):
        self.assertEqual(extract_ac("- [ ] a\n- [ ] b", max_items=-1), AcResult((), "tasklist", 2))
        self.assertEqual(extract_ac("AC-1: a", max_items=-5), AcResult((), "none", 0))

    # --- rule section ---
    def test_issue_example(self):
        body = ("Crash on empty roster.\n\n## Acceptance criteria\n- [ ] `aiset` starts with 0 members\n"
                "- [ ] a test covers it\n  - on Windows too\n\n## Notes\n- not this")
        self.assertEqual(extract_ac(body), AcResult((AcItem("AC-1", "`aiset` starts with 0 members", 4),
                                                     AcItem("AC-2", "a test covers it; on Windows too", 5)),
                                                    "section", 0))

    def test_section_headings(self):
        for head in ("## Acceptance Criteria:", "**Definition of done**", "### Done when", "# acceptance",
                     "**Done when:**"):
            r = extract_ac(f"{head}\n- one\n")
            self.assertEqual((r.rule, r.items), ("section", (AcItem("AC-1", "one", 2),)), head)

    def test_section_end(self):
        r = extract_ac("## Acceptance criteria\n- a\n### Sub\n- b\n## Notes\n- c")
        self.assertEqual([i.text for i in r.items], ["a", "b"])
        r = extract_ac("### Done when\n- a\n## Higher\n- b")
        self.assertEqual([i.text for i in r.items], ["a"])
        r = extract_ac("## Done when\n- a\n**Other**\n- b")
        self.assertEqual([i.text for i in r.items], ["a"])
        r = extract_ac("**Done when**\n- a\n### Sub\n- b")
        self.assertEqual([i.text for i in r.items], ["a"])

    def test_section_list_markers(self):
        r = extract_ac("## Acceptance\n1. one\n2) two\n* three\n+ [x] four\n- [ ]\n- [ ] five")
        self.assertEqual([i.text for i in r.items], ["one", "two", "three", "four", "five"])
        self.assertEqual([i.line for i in r.items], [2, 3, 4, 5, 7])

    def test_section_nested_and_continuation(self):
        r = extract_ac("## Done when\n- a\n  - b\n    - c\n- d\n  more text\n\n  not joined\n- e")
        self.assertEqual([(i.text, i.line) for i in r.items], [("a; b; c", 2), ("d more text", 5), ("e", 9)])

    def test_section_paragraphs(self):
        r = extract_ac("## Acceptance criteria\n\nfirst line\nsecond line\n\nother para\n\n## End")
        self.assertEqual(r.items, (AcItem("AC-1", "first line second line", 3), AcItem("AC-2", "other para", 6)))

    def test_section_first_with_items_wins(self):
        r = extract_ac("## Acceptance\n\n## Done when\n- real")
        self.assertEqual(r.items, (AcItem("AC-1", "real", 4),))

    def test_section_beats_tasklist(self):
        r = extract_ac("- [ ] outside\n## Acceptance criteria\n- inside")
        self.assertEqual((r.rule, r.items[0].text), ("section", "inside"))

    def test_ac_lines_beat_section(self):
        self.assertEqual(extract_ac("## Acceptance criteria\n- a\nAC-1: x").rule, "ac-lines")

    # --- normalisation ---
    def test_tasklist_normalisation(self):
        r = extract_ac("- [ ]\n- [ ]   \n* [x]  spaced \t out  **bold** `c`\n")
        self.assertEqual(r, AcResult((AcItem("AC-1", "spaced out **bold** `c`", 3),), "tasklist", 0))

    def test_max_len(self):
        r = extract_ac("- [ ] " + "a" * 400)
        self.assertEqual((len(r.items[0].text), r.items[0].text[-1]), (300, "…"))
        self.assertEqual(extract_ac("- [ ] " + "a" * 300).items[0].text, "a" * 300)

    def test_max_items_25(self):
        r = extract_ac("## Acceptance criteria\n" + "".join(f"- item {i}\n" for i in range(25)))
        self.assertEqual((r.rule, len(r.items), r.dropped), ("section", 20, 5))

    def test_closing_hashes(self):
        for head in ("## Acceptance criteria ##", "## Acceptance criteria #", "## Acceptance criteria\t##",
                     "**Acceptance criteria** :", "**Acceptance criteria**:\t"):
            self.assertEqual(extract_ac(f"{head}\n- a").rule, "section", head)
        for head in ("## Acceptance #criteria", "## Acceptance criteria#", "##", "## ##"):
            self.assertEqual(extract_ac(f"{head}\n- [ ] t").rule, "tasklist", head)
        self.assertEqual([i.text for i in extract_ac("## Done when\n- a\n## C#\n- b").items], ["a"])

    def test_comment_marker_in_inline_code_is_not_a_comment(self):
        r = extract_ac("- [ ] use `<!--` here\n- [ ] second")
        self.assertEqual([i.text for i in r.items], ["use `<!--` here", "second"])

    def test_real_comment_after_inline_code_is_hidden(self):
        r = extract_ac("- [ ] a `x` <!--\n- [ ] hidden\n--> b\n- [ ] c")
        self.assertEqual([i.text for i in r.items], ["a `x`", "c"])

    def test_unclosed_backtick_is_literal(self):
        r = extract_ac("- [ ] a ` <!-- hidden --> b\n- [ ] c")
        self.assertEqual([i.text for i in r.items], ["a ` b", "c"])

    def test_long_line_is_fast(self):
        # issue bodies are untrusted (up to 65536 chars); each takes milliseconds, a quadratic regex takes minutes
        n = 65536
        for body in ("# a" + " " * n + "x", "**a**" + " " * n + "x", "## " + "#" * n, "## a" + " #" * (n // 2),
                     "**" + " " * n + ":", "- [ ]" + " " * n, "AC-1:" + " " * n, "1." + " " * n + "x",
                     "## Done when\n- a\n" + " " * n + "x"):
            start = time.perf_counter()
            extract_ac(body)
            self.assertLess(time.perf_counter() - start, 2.0, body[:12])


if __name__ == "__main__":
    unittest.main()
