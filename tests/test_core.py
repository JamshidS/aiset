"""Regression tests for Transcript.state using synthetic Claude Code JSONL fixtures."""
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from aiset import core  # noqa: E402
from aiset.core import (  # noqa: E402
    DONE,
    IDLE,
    OFF,
    THINKING,
    WAITING,
    WORKING,
    Transcript,
    bash_targets,
    describe_tool,
)


BASE_TIME = datetime(2026, 10, 23, tzinfo=timezone.utc).timestamp()
FIXTURE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "transcripts")


class TranscriptStateTest(unittest.TestCase):
    def transcript(self, fixture_name, kind="main"):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        path = os.path.join(temp_dir.name, fixture_name)
        source = os.path.join(FIXTURE_DIR, fixture_name)
        with open(source, encoding="utf-8") as fixture:
            content = fixture.read()
        with open(path, "w", encoding="utf-8") as fixture:
            fixture.write(content)
        os.utime(path, (BASE_TIME, BASE_TIME))
        transcript = Transcript(path, kind, "synthetic-project")
        transcript.refresh()
        return transcript

    def test_no_parsed_activity_is_off(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, "empty.jsonl")
            with open(path, "w", encoding="utf-8") as fixture:
                fixture.write("")
            os.utime(path, (BASE_TIME, BASE_TIME))
            transcript = Transcript(path, "main", "synthetic-project")
            transcript.refresh()
            self.assertEqual(transcript.state(BASE_TIME), (OFF, ""))

    def test_recent_user_message_means_thinking_until_ten_minutes(self):
        transcript = self.transcript("thinking.jsonl")
        self.assertEqual(transcript.state(BASE_TIME + 599)[0], THINKING)
        self.assertEqual(transcript.state(BASE_TIME + 600)[0], IDLE)

    def test_tool_call_is_working_up_to_two_minutes(self):
        transcript = self.transcript("working.jsonl")
        self.assertEqual(transcript.state(BASE_TIME + 119)[0], WORKING)
        self.assertEqual(transcript.state(BASE_TIME + 120)[0], WORKING)

    def test_tool_call_waits_for_approval_after_two_minutes_and_stops_after_thirty(self):
        transcript = self.transcript("working.jsonl")
        state, activity = transcript.state(BASE_TIME + 121)
        self.assertEqual(state, WAITING)
        self.assertTrue(activity.startswith("Waiting for your approval? · "))
        self.assertEqual(transcript.state(BASE_TIME + 1800)[0], WAITING)
        state, activity = transcript.state(BASE_TIME + 1801)
        self.assertEqual(state, IDLE)
        self.assertTrue(activity.startswith("Stopped mid-task · "))

    def test_explicit_question_waits_immediately(self):
        transcript = self.transcript("asking.jsonl")
        state, activity = transcript.state(BASE_TIME)
        self.assertEqual(state, WAITING)
        self.assertIn("Which option should I use?", activity)
        self.assertEqual(transcript.state(BASE_TIME + 1801)[0], WAITING)

    def test_subagent_handback_delivers_report(self):
        transcript = self.transcript("subagent-report.jsonl", kind="sub")
        self.assertEqual(transcript.state(BASE_TIME + 60), (DONE, "Report delivered"))

    def test_subagent_final_text_delivers_report(self):
        transcript = self.transcript("subagent-say.jsonl", kind="sub")
        self.assertEqual(transcript.state(BASE_TIME + 60), (DONE, "Report delivered"))

    def test_subagent_report_is_not_done_after_later_tool_activity(self):
        transcript = self.transcript("subagent-report-then-tool.jsonl", kind="sub")
        self.assertEqual(transcript.report, "Completed the assigned review.")
        self.assertEqual(transcript.state(BASE_TIME + 60)[0], WORKING)

    def test_silent_subagent_stops_only_after_three_minutes(self):
        transcript = self.transcript("subagent-silent.jsonl", kind="sub")
        self.assertEqual(transcript.state(BASE_TIME + 180)[0], WORKING)
        state, activity = transcript.state(BASE_TIME + 181)
        self.assertEqual(state, IDLE)
        self.assertTrue(activity.startswith("Stopped 3m ago (no activity) · "))


class DescribeToolTest(unittest.TestCase):
    def test_bash_test_runners_are_test(self):
        for cmd in ("pytest -q tests", "npm test", "npm run test -- --watch=false", "ruff check src"):
            with self.subTest(cmd=cmd):
                self.assertEqual(describe_tool("Bash", {"command": cmd}), ("test", cmd))

    def test_other_bash_commands_are_shell(self):
        self.assertEqual(describe_tool("Bash", {"command": "ls -la"}), ("shell", "ls -la"))

    def test_bash_description_wins_over_the_command(self):
        inp = {"command": "pytest -q", "description": "Run the unit tests"}
        self.assertEqual(describe_tool("Bash", inp), ("test", "Run the unit tests"))

    def test_bash_command_is_clipped(self):
        kind, text = describe_tool("Bash", {"command": "echo " + "x" * 200})
        self.assertEqual(kind, "shell")
        self.assertEqual(len(text), 120)
        self.assertTrue(text.endswith("…"))

    def test_file_tools_show_the_base_name(self):
        self.assertEqual(describe_tool("Read", {"file_path": "/repo/src/a.py"}), ("read", "Reading a.py"))
        self.assertEqual(describe_tool("Edit", {"file_path": "/repo/src/a.py"}), ("edit", "Editing a.py"))
        self.assertEqual(describe_tool("Write", {"file_path": "/repo/b.md"}), ("edit", "Writing b.md"))
        self.assertEqual(
            describe_tool("NotebookEdit", {"notebook_path": "/repo/nb/c.ipynb"}),
            ("edit", "Editing c.ipynb"),
        )

    def test_search_tools_show_the_pattern(self):
        self.assertEqual(describe_tool("Grep", {"pattern": "def main"}), ("search", "Searching for def main"))
        self.assertEqual(describe_tool("Glob", {"pattern": "**/*.py"}), ("search", "Searching for **/*.py"))

    def test_delegation_shows_the_agent_and_description(self):
        inp = {"subagent_type": "reviewer", "description": "Review the diff"}
        self.assertEqual(describe_tool("Agent", inp), ("delegate", "Assigned reviewer: Review the diff"))
        self.assertEqual(describe_tool("Task", inp), ("delegate", "Assigned reviewer: Review the diff"))
        self.assertEqual(
            describe_tool("Task", {"description": "Look around"}),
            ("delegate", "Assigned an agent: Look around"),
        )

    def test_ask_user_question_shows_the_first_question(self):
        inp = {"questions": [{"question": "Ship it?"}, {"question": "Really?"}]}
        self.assertEqual(describe_tool("AskUserQuestion", inp), ("ask", "Asking you: Ship it?"))

    def test_web_tools(self):
        self.assertEqual(describe_tool("WebSearch", {"query": "python 3.9"}), ("web", "Web: python 3.9"))
        self.assertEqual(
            describe_tool("WebFetch", {"url": "https://example.com"}),
            ("web", "Web: https://example.com"),
        )

    def test_mcp_tools_use_the_tool_name(self):
        self.assertEqual(describe_tool("mcp__server__some_tool", {}), ("tool", "Using some tool"))

    def test_unknown_tools_fall_back_to_the_name(self):
        self.assertEqual(describe_tool("MysteryTool", {"x": 1}), ("tool", "MysteryTool"))

    def test_missing_input_does_not_crash(self):
        for name in ("Bash", "Read", "Edit", "Write", "NotebookEdit", "Grep", "Glob", "Agent", "Task",
                     "SendMessage", "AskUserQuestion", "WebSearch", "WebFetch", "Skill", "mcp__s__t", "Other"):
            with self.subTest(name=name):
                kind, text = describe_tool(name, None)
                self.assertIsInstance(kind, str)
                self.assertIsInstance(text, str)


class BashTargetsTest(unittest.TestCase):
    """Expected paths go through os.path.normpath, as bash_targets does, so they match on Windows too."""

    def test_read_commands(self):
        self.assertEqual(bash_targets("cat a.py"), [("read", "a.py", None)])
        self.assertEqual(bash_targets("head -n 20 a.py"), [("read", "a.py", None)])
        self.assertEqual(bash_targets("tail -n 5 a.py b.md"), [("read", "a.py", None), ("read", "b.md", None)])

    def test_sed_print_range_is_a_read_with_lines(self):
        self.assertEqual(bash_targets("sed -n 10,20p a.py"), [("read", "a.py", "10–20")])

    def test_sed_in_place_is_an_edit(self):
        self.assertEqual(bash_targets("sed -i 's/x/y/' a.py"), [("edit", "a.py", None)])

    def test_redirect_and_tee_are_edits(self):
        self.assertEqual(bash_targets("echo hi > out.txt"), [("edit", "out.txt", None)])
        self.assertEqual(bash_targets("echo hi >> out.txt"), [("edit", "out.txt", None)])
        self.assertEqual(bash_targets("echo hi | tee out.txt"), [("edit", "out.txt", None)])

    def test_grep_searches_the_path_not_the_pattern(self):
        self.assertEqual(
            bash_targets("grep -n foo src/a.py"),
            [("search", os.path.normpath("src/a.py"), None)],
        )

    def test_grep_with_dash_e_has_no_positional_pattern(self):
        self.assertEqual(bash_targets("grep -e foo a.py"), [("search", "a.py", None)])

    def test_cd_resolves_relative_paths(self):
        self.assertEqual(
            bash_targets("cd /repo && cat a.py"),
            [("read", os.path.normpath(os.path.join("/repo", "a.py")), None)],
        )

    def test_variable_assignments_are_expanded(self):
        self.assertEqual(
            bash_targets("T=/repo; cat $T/a.py"),
            [("read", os.path.normpath("/repo/a.py"), None)],
        )
        self.assertEqual(
            bash_targets('T="/repo"; cat ${T}/a.py'),
            [("read", os.path.normpath("/repo/a.py"), None)],
        )

    def test_heredoc_body_is_not_read_as_commands(self):
        cmd = "cat > f.py <<'EOF'\ncat secret.py\nrm -rf b.py\nEOF"
        self.assertEqual(bash_targets(cmd), [("edit", "f.py", None)])

    def test_globs_urls_and_unknown_commands_add_nothing(self):
        for cmd in ("cat *.py", "cat https://example.com/a.py", "python x.py", "rm a.py", ""):
            with self.subTest(cmd=cmd):
                self.assertEqual(bash_targets(cmd), [])

    def test_paths_without_an_extension_are_dropped_unless_they_exist(self):
        self.assertEqual(bash_targets("cat no-such-file-here"), [])
        with tempfile.TemporaryDirectory() as tmp:
            # Single quotes keep Windows backslashes through shlex.
            self.assertEqual(
                bash_targets(f"ls '{tmp}'"),
                [("search", os.path.normpath(tmp), None)],
            )


def jsonl(record):
    """One compact JSONL line, as Claude Code writes it (the long-file scan matches compact JSON)."""
    return json.dumps(record, separators=(",", ":")) + "\n"


def assistant(msg_id, output_tokens, content=None):
    return jsonl({
        "type": "assistant",
        "timestamp": "2026-10-23T00:00:00Z",
        "message": {
            "id": msg_id,
            "model": "claude-sonnet-4-5",
            "content": content or [{"type": "text", "text": f"reply {msg_id}"}],
            "usage": {"input_tokens": 1, "output_tokens": output_tokens},
        },
    })


def read_call(tool_id, path):
    return [{"type": "tool_use", "id": tool_id, "name": "Read", "input": {"file_path": path}}]


class TranscriptRefreshTest(unittest.TestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.path = os.path.join(temp_dir.name, "session.jsonl")

    def write(self, text, mode="a"):
        # newline="\n" keeps byte offsets the same on Windows
        with open(self.path, mode, encoding="utf-8", newline="\n") as f:
            f.write(text)

    def transcript(self):
        transcript = Transcript(self.path, "main", "synthetic-project")
        transcript.refresh()
        return transcript

    def snapshot(self, transcript):
        return (dict(transcript.totals), len(transcript.events), transcript.offset, transcript.size)

    def test_appended_lines_are_parsed_once(self):
        self.write(assistant("m1", 10) + assistant("m2", 20), "w")
        transcript = self.transcript()
        self.assertEqual(transcript.totals["output"], 30)
        self.assertEqual(transcript.totals["turns"], 2)
        self.assertEqual(len(transcript.events), 2)

        self.write(assistant("m3", 5) + assistant("m4", 7))
        transcript.refresh()
        self.assertEqual(transcript.totals["output"], 42)
        self.assertEqual(transcript.totals["turns"], 4)
        self.assertEqual(len(transcript.events), 4)
        self.assertEqual(transcript.offset, os.path.getsize(self.path))

        before = self.snapshot(transcript)
        transcript.refresh()
        self.assertEqual(self.snapshot(transcript), before)

    def test_unchanged_file_is_not_parsed_again(self):
        self.write(assistant("m1", 10), "w")
        transcript = self.transcript()
        with mock.patch.object(core, "open", create=True) as opened, \
                mock.patch.object(transcript, "_parse") as parse:
            transcript.refresh()
        opened.assert_not_called()
        parse.assert_not_called()

    def test_partial_last_line_waits_for_its_newline(self):
        self.write(assistant("m1", 10), "w")
        transcript = self.transcript()

        # one complete line plus a half-written one (no trailing newline yet) in the same read
        self.write(assistant("m2", 20))
        complete = os.path.getsize(self.path)
        line = assistant("m3", 5)
        self.write(line[:-1])
        transcript.refresh()
        self.assertEqual(transcript.totals["output"], 30)
        self.assertEqual(len(transcript.events), 2)
        self.assertEqual(transcript.offset, complete)

        self.write("\n")
        transcript.refresh()
        self.assertEqual(transcript.totals["output"], 35)
        self.assertEqual(transcript.totals["turns"], 3)
        self.assertEqual(len(transcript.events), 3)
        self.assertEqual(transcript.offset, os.path.getsize(self.path))

        transcript.refresh()
        self.assertEqual(transcript.totals["output"], 35)
        self.assertEqual(len(transcript.events), 3)

    def test_partial_first_line_is_not_parsed(self):
        self.write(assistant("m1", 10)[:-1], "w")
        transcript = self.transcript()
        self.assertEqual(transcript.offset, 0)
        self.assertEqual(len(transcript.events), 0)
        self.write("\n")
        transcript.refresh()
        self.assertEqual(transcript.totals["output"], 10)
        self.assertEqual(len(transcript.events), 1)

    def test_same_message_on_two_lines_counts_tokens_once(self):
        # Claude Code logs one API message once per content block
        self.write(assistant("m1", 10) + assistant("m1", 10, read_call("t1", "/repo/a.py")), "w")
        transcript = self.transcript()
        self.assertEqual(transcript.totals["output"], 10)
        self.assertEqual(transcript.totals["turns"], 1)
        self.assertEqual(len(transcript.events), 2)

    def test_long_file_replays_only_the_tail_but_counts_the_head(self):
        head = assistant("h1", 100, read_call("t1", "/repo/head.py")) + assistant("h2", 200)
        padding = "".join(assistant(f"p{i}", 0) for i in range(5))
        self.write(head + padding, "w")
        tail = "".join(assistant(f"t{i}", 1) for i in range(5)) + assistant("t5", 1, read_call("t2", "/repo/tail.py"))
        self.write(tail)
        tail_bytes = len(tail.encode("utf-8"))
        self.assertGreater(os.path.getsize(self.path), tail_bytes + 1)

        with mock.patch.object(core, "TAIL_BYTES", tail_bytes + 1):
            transcript = self.transcript()

        self.assertEqual(transcript.totals["output"], 306)
        self.assertEqual(transcript.files[("read", "/repo/head.py")], 1)
        self.assertEqual(transcript.files[("read", "/repo/tail.py")], 1)
        texts = [e["text"] for e in transcript.events]
        self.assertEqual(len(texts), 6)
        self.assertNotIn("Reading head.py", texts)
        self.assertNotIn("reply h2", texts)
        self.assertIn("Reading tail.py", texts)
        self.assertEqual(transcript.offset, os.path.getsize(self.path))

    def test_a_record_that_fills_the_tail_is_counted_once(self):
        # the last complete record, or an unfinished one, can be longer than the tail that is replayed
        records = [assistant("m1", 10, read_call("t1", "/repo/a.py")), assistant("m2", 20, read_call("t2", "/repo/b.py")),
                   assistant("m3", 30, [{"type": "text", "text": "x" * 900}]), assistant("m4", 40, read_call("t4", "/repo/c.py"))]
        data = "".join(records)
        self.write(data, "w")
        whole = self.transcript()
        with mock.patch.object(core, "TAIL_BYTES", 600):
            for first in range(1, len(data) + 1):
                with self.subTest(first_read=first):
                    self.write(data[:first], "w")
                    transcript = self.transcript()
                    complete = data[:first].count("\n")
                    self.assertEqual(transcript.offset, len("".join(records[:complete])))
                    self.assertEqual(sum(transcript.files.values()), min(complete, 2) + (complete == 4))
                    self.assertEqual(transcript.last is None, complete == 0)

                    before = {**vars(transcript), "files": dict(transcript.files), "events": list(transcript.events)}
                    transcript.refresh()
                    self.assertEqual({**vars(transcript), "events": list(transcript.events)}, before)

                    self.write(data[first:])
                    transcript.refresh()
                    self.assertEqual((transcript.files, transcript.totals, transcript.last), (whole.files, whole.totals, whole.last))

    def test_file_rewritten_shorter_is_read_again_from_the_start(self):
        self.write(assistant("m1", 10, read_call("t1", "/repo/old.py")) + assistant("m2", 20) + assistant("m3", 30), "w")
        transcript = self.transcript()
        transcript.parent = parent = Transcript(self.path + ".lead", "main", "synthetic-project")
        old_size = os.path.getsize(self.path)

        self.write(assistant("n1", 7), "w")
        self.assertLess(os.path.getsize(self.path), old_size)
        transcript.refresh()

        fresh = self.transcript()
        fresh.parent = parent  # set by the Office, not read from the file
        self.assertEqual(vars(transcript), vars(fresh))
        self.assertEqual(transcript.totals["output"], 7)
        self.assertEqual([e["text"] for e in transcript.events], ["reply n1"])
        self.assertEqual(dict(transcript.files), {})

    def test_rewrite_ending_inside_an_unfinished_last_line_is_read_again(self):
        self.write(assistant("m1", 10) + assistant("m2", 20) + assistant("m3", 30)[:-1], "w")
        transcript = self.transcript()
        offset, size = transcript.offset, transcript.size
        self.assertLess(offset, size)

        # one different line that ends past what was parsed but before the old end of the file
        pad = offset + 10 - len(assistant("n1", 7, [{"type": "text", "text": ""}]).encode("utf-8"))
        self.write(assistant("n1", 7, [{"type": "text", "text": "x" * pad}]), "w")
        self.assertTrue(offset < os.path.getsize(self.path) < size)
        transcript.refresh()

        self.assertEqual(vars(transcript), vars(self.transcript()))
        self.assertEqual(transcript.totals["output"], 7)

    def test_subagent_rewritten_shorter_keeps_its_meta(self):
        meta = {"agentType": "reviewer", "description": "Review the diff", "toolUseId": "toolu_1"}
        self.write(assistant("m1", 10) + assistant("m2", 20), "w")
        transcript = Transcript(self.path, "sub", "synthetic-project", meta)
        transcript.refresh()

        self.write(assistant("n1", 7), "w")
        transcript.refresh()

        fresh = Transcript(self.path, "sub", "synthetic-project", meta)
        fresh.refresh()
        self.assertEqual(vars(transcript), vars(fresh))
        self.assertEqual((transcript.agent_type, transcript.title), ("reviewer", "Review the diff"))

    def test_missing_file_is_ignored(self):
        transcript = Transcript(self.path, "main", "synthetic-project")
        transcript.refresh()
        self.assertEqual((transcript.offset, transcript.size), (0, -1))
        self.assertEqual(len(transcript.events), 0)
        self.assertEqual(transcript.totals, {})


ROSTER = {"members": []}


class OfficeScanTest(unittest.TestCase):
    """Office.scan over a synthetic ~/.claude/projects, for the workspace whose folder slug is "ws"."""

    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.projects = temp_dir.name
        for name, value in (("PROJECTS", self.projects), ("WS_SLUG", "ws")):
            patcher = mock.patch.object(core, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def age(self, path, seconds):
        when = time.time() - seconds
        os.utime(path, (when, when))

    def write(self, path, name, age):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(assistant(name, 1))
        self.age(path, age)
        return path

    def session(self, folder, name, age):
        return self.write(os.path.join(self.projects, folder, name + ".jsonl"), name, age)

    def sub(self, lead, name, age):
        return self.write(os.path.join(lead[:-6], "subagents", name + ".jsonl"), name, age)

    def offices(self, hours=1, days=2):
        office, brain = core.Office(ROSTER, hours), core.Office(ROSTER, days * 24)
        office.history = brain  # as server.main links them
        return office, brain

    def test_other_workspaces_are_skipped_before_stat_and_subagent_glob(self):
        mine = self.session("ws", "mine", 60)
        sub = self.sub(mine, "agent-a", 60)
        theirs = self.session("other", "theirs", 60)
        self.sub(theirs, "agent-b", 60)
        stats, globs = [], []
        getmtime, glob = os.path.getmtime, core.glob
        with mock.patch.object(core.os.path, "getmtime", side_effect=lambda p: stats.append(p) or getmtime(p)), \
                mock.patch.object(core, "glob", side_effect=lambda pattern: globs.append(pattern) or glob(pattern)):
            live = core.Office(ROSTER, 1).scan()
        self.assertEqual([t.path for t in live], [mine, sub])
        other = os.path.join(self.projects, "other", "")
        self.assertEqual([p for p in stats + globs if p.startswith(other)], [])

    def test_both_offices_resolve_a_file_to_one_transcript(self):
        office, brain = self.offices()
        lead = self.session("ws", "lead", 60)
        sub = self.sub(lead, "agent-a", 60)
        office.scan()
        brain.scan()
        self.assertIs(brain.transcripts[lead], office.transcripts[lead])
        self.assertIs(brain.transcripts[sub], office.transcripts[sub])
        self.assertIs(brain.transcripts[sub].parent, brain.transcripts[lead])

    def test_scan_evicts_only_what_every_sharing_window_has_left(self):
        office, brain = self.offices(hours=1, days=2)
        live = self.session("ws", "live", 60)
        aged_sub = self.sub(live, "agent-old", 86400)  # a finished subagent of a session still running
        older = self.session("ws", "older", 86400)  # inside the two-day window only
        gone = self.session("ws", "gone", 86400)
        gone_sub = self.sub(gone, "agent-g", 86400)
        busy = self.session("ws", "busy", 3 * 86400)  # an old lead whose subagent is still working
        busy_sub = self.sub(busy, "agent-b", 60)
        office.scan()
        brain.scan()
        kept_older, kept_busy, old_gone = brain.transcripts[older], brain.transcripts[busy], brain.transcripts[gone]
        old_aged_sub = brain.transcripts[aged_sub]
        office.scan()  # the shorter window keeps a subagent that is still inside the Brain's window
        self.assertIs(brain.transcripts.get(aged_sub), old_aged_sub)

        self.age(gone, 3 * 86400)
        self.age(gone_sub, 3 * 86400)
        self.age(aged_sub, 3 * 86400)
        shown = [t.path for t in office.scan()]  # the shorter window scans first
        for o in (office, brain):
            self.assertNotIn(gone, o.transcripts)
            self.assertNotIn(gone_sub, o.transcripts)
            self.assertNotIn(aged_sub, o.transcripts)
        self.assertIs(brain.transcripts.get(older), kept_older)
        self.assertIs(brain.transcripts.get(busy), kept_busy)
        self.assertNotIn(older, office.transcripts)
        self.assertEqual(sorted(shown), sorted([live, busy, busy_sub]))

        # the windows can change at runtime: the Brain's window is now the shorter one
        office.window, brain.window = 2 * 86400, 3600
        brain.scan()
        self.assertIs(brain.transcripts.get(older), kept_older)
        self.assertIs(brain.transcripts.get(busy), kept_busy)

        # an evicted transcript that comes back is read again from the start
        for path in (gone, aged_sub):
            with open(path, "a", encoding="utf-8", newline="\n") as f:
                f.write(assistant("again", 5))
        office.scan()
        self.assertIsNot(office.transcripts[aged_sub], old_aged_sub)
        again = office.transcripts[gone]
        self.assertIsNot(again, old_gone)
        fresh = Transcript(gone, "main", "ws")
        fresh.refresh()
        self.assertEqual(vars(again), vars(fresh))


if __name__ == "__main__":
    unittest.main()
