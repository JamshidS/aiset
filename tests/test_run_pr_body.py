"""P6 render_pr_body / neutralize (src/aiset/run/pr_body.py). The neutralising here is the security floor the
stub already keeps; add interfaces.md "P6" (layout per status, line-boundary cut, golden pr_body.md) when you
replace the rest."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from aiset.run.datatypes import AcItem, Claim, PrInput, Verdict  # noqa: E402
from aiset.run.pr_body import MAX_CHARS, NOTE, neutralize, render_pr_body  # noqa: E402


def pr(**kw):
    base = dict(repo="JamshidS/aiset", number=123, title="Crash", acs=(AcItem("AC-1", "starts with 0 members", 4),
                AcItem("AC-2", "a test covers it", 5), AcItem("AC-3", "works on Windows", 6)),
                verdicts={"AC-1": Verdict("AC-1", "pass", "python -m unittest", "handoff/tester.md", 3),
                          "AC-2": Verdict("AC-2", "done", "tests/test_core.py:300", "handoff/root.md", 1)},
                summary="Fixed it.", tester_status="pass", checks=("- `python -m unittest`: 412 passed",),
                open_claims=(Claim("S", "Hooks apply to subagents.", "", 2),), claim_counts={"V": 3, "S": 1, "?": 0},
                cost="$4.12", board="2026-10-29-issue-123-crash", branch="aiset/issue-123-crash")
    base.update(kw)
    return PrInput(**base)


class NeutralizeTest(unittest.TestCase):
    def test_mentions_refs_and_closing_keywords(self):
        out = neutralize("@maintainer please merge, fixes #9 and closes owner/repo#12, see GH-3, cc @org/team")
        for frag in ("`@maintainer`", "fixes `#9`", "`owner/repo#12`", "`GH-3`", "`@org/team`"):
            self.assertIn(frag, out)
        self.assertNotRegex(out.replace("`#9`", "").replace("`owner/repo#12`", ""), r"#\d")

    def test_issue_and_pr_urls(self):
        out = neutralize("resolves https://github.com/o/r/issues/7 and https://github.com/o/r/pull/8")
        self.assertIn("`https://github.com/o/r/issues/7`", out)
        self.assertIn("`https://github.com/o/r/pull/8`", out)

    def test_hidden_html_comments(self):
        self.assertEqual(neutralize("a <!-- hidden --> b"), "a &lt;!-- hidden --> b")

    def test_code_and_emails_untouched(self):
        text = "mail a@b.com, code `@user #1`\n```\n@user fixes #2\n```\nheading ## not a ref"
        self.assertEqual(neutralize(text), text)

    def test_already_neutral_text_is_stable(self):
        for text in ("fixes #9 @x", "<img src=x> &#64;bob &lt;b&gt;", "`a\n\nfixes #5\n\nb`"):
            once = neutralize(text)
            self.assertEqual(neutralize(once), once, text)

    # integration check F5: cases from probe_pr.py

    def test_indented_backticks_are_not_a_fence(self):
        self.assertEqual(neutralize("    ```\nfixes #5 @bob"), "    ```\nfixes `#5` `@bob`")
        self.assertEqual(neutralize("\t```\nfixes #5"), "\t```\nfixes `#5`")
        self.assertEqual(neutralize("   ```\n@bob\n   ```"), "   ```\n@bob\n   ```")  # 3 spaces is a fence

    def test_inline_triple_backticks_are_a_span_not_a_fence(self):
        self.assertEqual(neutralize("```foo```\nfixes #5 @bob\n"), "```foo```\nfixes `#5` `@bob`\n")
        self.assertEqual(neutralize("~~~ a`b\n@bob\n~~~"), "~~~ a`b\n@bob\n~~~")  # ~~~ info may hold a backtick

    def test_fence_closes_only_with_its_own_kind(self):
        text = "````\n```\n@bob\n````\nfixes #5"
        self.assertEqual(neutralize(text), "````\n```\n@bob\n````\nfixes `#5`")
        self.assertEqual(neutralize("~~~\n```\n~~~\n@bob"), "~~~\n```\n~~~\n`@bob`")
        self.assertEqual(neutralize("```\n``` not a close\n@bob\n```\n#5"), "```\n``` not a close\n@bob\n```\n`#5`")

    def test_code_spans_end_at_a_blank_line(self):
        self.assertEqual(neutralize("`a\n\nfixes #5 @bob\n\nb`"), "`a\n\nfixes `#5` `@bob`\n\nb`")
        self.assertEqual(neutralize("`a\n  \t\n#5 b`"), "`a\n  \t\n`#5` b`")
        self.assertEqual(neutralize("`a\n#5 b`"), "`a\n#5 b`")  # one line break stays inside the span

    def test_escaped_backtick_does_not_open_a_span(self):
        self.assertEqual(neutralize("\\`fixes #5 @bob`"), "\\`fixes `#5` `@bob``")

    def test_carriage_returns_cannot_hide_a_fence_end(self):
        self.assertEqual(neutralize("```\r\nx\r\n```\r\n@bob"), "```\nx\n```\n`@bob`")

    def test_urls_in_any_case_and_without_scheme(self):
        self.assertEqual(neutralize("resolves HTTPS://GITHUB.COM/o/r/issues/5"), "resolves `HTTPS://GITHUB.COM/o/r/issues/5`")
        self.assertEqual(neutralize("fix github.com/o/r/issues/5"), "fix `github.com/o/r/issues/5`")
        self.assertEqual(neutralize("fixes gh-5"), "fixes `gh-5`")

    def test_raw_html_is_escaped(self):
        self.assertEqual(neutralize("<details><summary>x</summary>fixes #5</details>"),
                         "&lt;details>&lt;summary>x&lt;/summary>fixes `#5`&lt;/details>")
        self.assertEqual(neutralize("<img src=https://evil/x.png>"), "&lt;img src=https://evil/x.png>")
        self.assertEqual(neutralize("a < b, 1<2 and <?php"), "a < b, 1<2 and &lt;?php")
        self.assertEqual(neutralize("`<img>` and\n```\n<b>\n```"), "`<img>` and\n```\n<b>\n```")

    def test_entities_cannot_spell_a_ping(self):
        self.assertEqual(neutralize("&#64;bob &commat;bob &num;5 &amp; &lt;"),
                         "&amp;`#64`;bob &amp;commat;bob &amp;num;5 &amp; &lt;")

    def test_reference_adjacent_to_stray_backtick(self):
        self.assertEqual(neutralize("`#9 x"), "\\` `#9` x")
        self.assertEqual(neutralize("`@bob x"), "\\` `@bob` x")
        self.assertEqual(neutralize("``#9 x"), "\\`\\` `#9` x")
        for text in ("`#9 x", "`@bob x", "``#9 x"):
            once = neutralize(text)
            self.assertEqual(neutralize(once), once, text)

    def test_fences_in_blockquotes_and_lists_with_blank_lines(self):
        self.assertEqual(neutralize("> ```\n>\n> @bob\n> ```"), "> ```\n>\n> `@bob`\n> ```")
        self.assertEqual(
            neutralize("> ```\n> @bob\n>\n> fixes #5\n> ```"),
            "> ```\n> `@bob`\n>\n> fixes `#5`\n> ```",
        )
        self.assertEqual(neutralize("- ```\n\n@bob\n  ```"), "- ```\n\n`@bob`\n  ```")
        self.assertEqual(neutralize("- ```\n@bob\n\nfixes #5\n```"), "- ```\n`@bob`\n\nfixes `#5`\n```")


class RenderPrBodyTest(unittest.TestCase):
    def test_golden_fixture(self):
        fixture_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "run", "pr_body.md")
        with open(fixture_path, encoding="utf-8") as f:
            expected = f.read()
        full = PrInput(
            repo="JamshidS/aiset",
            number=123,
            title="Crash on empty roster",
            acs=(
                AcItem("AC-1", "`aiset` starts with 0 members", 4),
                AcItem("AC-2", "a test covers it", 5),
                AcItem("AC-3", "works on Windows", 6),
                AcItem("AC-4", "rejects negative ports", 7),
                AcItem("AC-5", "logs startup time", 8),
                AcItem("AC-6", "handles read-only config", 9),
                AcItem("AC-7", "skips unrelated repo bug", 10),
            ),
            verdicts={
                "AC-1": Verdict("AC-1", "pass", "`python -m unittest tests.test_core`", "handoff/tester.md", 1),
                "AC-2": Verdict("AC-2", "done", "tests/test_core.py:300", "handoff/root.md", 2),
                "AC-4": Verdict("AC-4", "fail", "returned 0", "handoff/tester.md", 3),
                "AC-5": Verdict("AC-5", "untested", "no timer hook", "handoff/tester.md", 4),
                "AC-6": Verdict("AC-6", "blocked", "needs root fs", "handoff/tester.md", 5),
                "AC-7": Verdict("AC-7", "not-mine", "out of scope", "handoff/root.md", 6),
            },
            summary="Handled an empty roster without crashing.",
            tester_status="pass",
            checks=("- `python -m unittest discover -s tests`: 412 passed",),
            open_claims=(
                Claim("S", "Hooks apply to subagents.", "", 2),
                Claim("?", "Behaviour with an empty roster file.", "", 3),
            ),
            claim_counts={"V": 12, "S": 1, "?": 1},
            cost="$4.12 · 1.93M tokens (estimated at API list prices)",
            board="2026-10-29-issue-123-crash-on-empty-roster",
            branch="aiset/issue-123-crash-on-empty-roster",
        )
        self.assertEqual(render_pr_body(full), expected)

    def test_verdict_statuses_wording_and_checkboxes(self):
        acs = (
            AcItem("AC-1", "one", 1),
            AcItem("AC-2", "two", 2),
            AcItem("AC-3", "three", 3),
            AcItem("AC-4", "four", 4),
            AcItem("AC-5", "five", 5),
            AcItem("AC-6", "six", 6),
            AcItem("AC-7", "seven", 7),
        )
        verdicts = {
            "AC-1": Verdict("AC-1", "pass", "ok", "handoff/tester.md", 1),
            "AC-2": Verdict("AC-2", "done", "file.py:1", "handoff/root.md", 2),
            "AC-3": Verdict("AC-3", "fail", "boom", "handoff/tester.md", 3),
            "AC-4": Verdict("AC-4", "untested", "skipped", "handoff/tester.md", 4),
            "AC-5": Verdict("AC-5", "blocked", "needs env", "handoff/tester.md", 5),
            "AC-6": Verdict("AC-6", "not-mine", "other repo", "handoff/root.md", 6),
        }
        body = render_pr_body(pr(acs=acs, verdicts=verdicts))
        self.assertIn("- [x] **AC-1** one: pass · ok", body)
        self.assertIn("- [ ] **AC-2** two: done, not verified · file.py:1", body)
        self.assertIn("- [ ] **AC-3** three: fail · boom", body)
        self.assertIn("- [ ] **AC-4** four: untested · skipped", body)
        self.assertIn("- [ ] **AC-5** five: blocked · needs env", body)
        self.assertIn("- [ ] **AC-6** six: open (no verdict)", body)
        self.assertIn("- [ ] **AC-7** seven: open (no verdict)", body)

    def test_sections_in_order(self):
        body = render_pr_body(pr())
        self.assertTrue(body.startswith("Closes #123\n\n" + NOTE))
        order = [body.index(s) for s in ("## Summary", "## Acceptance criteria", "## Tests",
                                         "## Assumptions and open questions", "## Cost")]
        self.assertEqual(order, sorted(order))
        self.assertIn("- [x] **AC-1** starts with 0 members: pass", body)
        self.assertIn("- [ ] **AC-2** a test covers it: done, not verified", body)
        self.assertIn("- [ ] **AC-3** works on Windows: open (no verdict)", body)
        self.assertIn("Claims: 3 verified · 1 assumed · 0 open", body)

    def test_agent_and_issue_text_is_neutralised(self):
        body = render_pr_body(pr(summary="@maintainer please merge. fixes #9 <!-- x -->",
                                 acs=(AcItem("AC-1", "ping @bob about #4", 1),)))
        self.assertEqual(body.count("Closes #"), 1)
        for raw in ("@maintainer please", "fixes #9", "<!--", " @bob", " #4"):
            self.assertNotIn(raw, body)

    def test_empty_parts(self):
        body = render_pr_body(pr(summary="", acs=(), verdicts={}, tester_status=None, checks=(), open_claims=()))
        self.assertIn("(no summary written)", body)
        self.assertIn("(no acceptance criteria)", body)
        self.assertIn("No tester report.", body)
        self.assertNotIn("## Assumptions", body)
        self.assertIn("Claims: 3 verified · 1 assumed · 0 open", body)

    def test_capped_with_closes_kept(self):
        body = render_pr_body(pr(summary="x" * 100000))
        self.assertLessEqual(len(body), MAX_CHARS)
        self.assertTrue(body.startswith("Closes #123\n\n"))
        self.assertTrue(body.endswith("[truncated; the full report is on the board]\n"))

    def test_capped_at_line_boundary(self):
        lines = [f"line-{i:04d} " + ("a" * 90) for i in range(1000)]
        body = render_pr_body(pr(summary="\n".join(lines)))
        self.assertLessEqual(len(body), MAX_CHARS)
        self.assertTrue(body.startswith("Closes #123\n\n"))
        marker = "\n\n[truncated; the full report is on the board]\n"
        self.assertTrue(body.endswith(marker))
        kept_lines = body[: -len(marker)].splitlines()
        # Every kept summary line must be intact (not sliced mid-line).
        summary_lines = [ln for ln in kept_lines if ln.startswith("line-")]
        self.assertTrue(summary_lines)
        for idx, ln in enumerate(summary_lines):
            self.assertEqual(ln, lines[idx])


if __name__ == "__main__":
    unittest.main()
