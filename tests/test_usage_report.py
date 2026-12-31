"""`aiset usage`: cost by agent and model, the most expensive runs, and findings that name the usual causes."""

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from aiset import core, usage  # noqa: E402


def turn(i, model, ctx, output=100):
    return {"type": "assistant", "message": {"id": f"m{i}", "model": model, "content": [{"type": "text", "text": "ok"}],
            "usage": {"input_tokens": 0, "cache_creation_input_tokens": 1000, "cache_read_input_tokens": ctx - 1000,
                      "output_tokens": output}}}


class UsageReportTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def transcript(self, name, kind, agent, turns):
        path = os.path.join(self.tmp.name, name + ".jsonl")
        with open(path, "w", encoding="utf-8") as f:
            if kind == "main":
                f.write(json.dumps({"type": "agent-setting", "agentSetting": agent}) + "\n")
            for t in turns:
                f.write(json.dumps(t) + "\n")
        t = core.Transcript(path, kind, "proj", {"agentType": agent} if kind == "sub" else None)
        t.refresh()
        return t

    def test_report(self):
        roster = {"team": "shop", "members": [
            {"id": "pm", "name": "Patron"}, {"id": "api", "name": "Deniz", "model": "sonnet"}, {"id": "tester", "name": "Derya"}]}
        pm = self.transcript("pm", "main", "pm", [turn(i, "claude-opus-5-5", 50_000 + 1000 * i) for i in range(210)])
        tester = self.transcript("t", "sub", "tester", [turn(1, "claude-opus-5-5", 200_000), turn(2, "claude-opus-5-5", 210_000)])
        api = self.transcript("a", "sub", "api", [turn(1, "claude-sonnet-5-5", 20_000), turn(2, "claude-haiku-5-5", 30_000)])
        self.assertEqual(tester.peak, 210_000)

        r = usage.summarize([pm, tester, api], roster, 150_000, top=2)
        self.assertEqual(r["runs"], 3)
        self.assertEqual(r["turns"], 214)
        self.assertEqual(r["tokens"]["output"], 214 * 100)
        rows = {(a["agent"], a["model"]): a for a in r["byAgent"]}
        self.assertEqual(rows[("pm (Patron)", "opus")]["turns"], 210)
        self.assertEqual(rows[("api (Deniz)", "sonnet")]["runs"], 1)
        self.assertEqual(rows[("api (Deniz)", "haiku")]["runs"], 1)
        self.assertEqual([x["agent"] for x in r["topRuns"]], ["pm (Patron)", "tester (Derya)"])  # by cost, cut at top
        self.assertEqual(r["topRuns"][1]["peakContext"], 210_000)

        text = "\n".join(r["findings"])
        self.assertIn("2 of 3 runs went past the context budget (150k", text)  # the tester, and the PM at 259k
        self.assertIn("Reading and checking on Opus/Fable (tester (Derya))", text)
        self.assertIn("1 lead session(s) ran over 200 turns", text)
        self.assertIn("No pinned model for Derya", text)
        self.assertNotIn("Deniz:", text)

        out = usage.render(r, 7, "shop")
        self.assertIn("aiset usage · shop · last 7 days · 3 runs, 214 turns", out)
        self.assertIn("what to change", out)

    def test_no_findings_and_no_activity(self):
        roster = {"members": [{"id": "pm", "name": "P"}, {"id": "api", "name": "D", "model": "sonnet"}]}
        api = self.transcript("a", "sub", "api", [turn(1, "claude-sonnet-5-5", 20_000)])
        self.assertEqual(usage.summarize([api], roster, 150_000)["findings"], [])
        self.assertEqual(usage.summarize([api], roster, 0)["findings"], [])  # budget 0: that check is off
        empty = usage.summarize([], roster, 150_000)
        self.assertIn("No agent activity", usage.render(empty, 7, "shop"))

    def test_tasks(self):
        tasks = {"2026-11-01-a": {"tokens": {"cost": 2.0, "turns": 5}, "agents": [{"agent": "api"}]},
                 "2026-11-02-b": {"tokens": {"cost": 9.0, "turns": 8}, "agents": [{"agent": "pm"}]},
                 "current:/x.jsonl": {"tokens": {"cost": 50.0, "turns": 1}, "agents": []}}
        r = usage.summarize([], {"members": [{"id": "pm", "name": "P"}]}, 150_000, tasks=tasks)
        self.assertEqual([t["task"] for t in r["topTasks"]], ["2026-11-02-b", "2026-11-01-a"])
        self.assertEqual(r["topTasks"][0]["agents"], ["pm (P)"])

    def test_context_budget_from_roster(self):
        self.assertEqual(core.context_budget({}), core.CONTEXT_BUDGET)
        self.assertEqual(core.context_budget({"contextBudget": 0}), 0)
        self.assertEqual(core.context_budget({"contextBudget": True}), core.CONTEXT_BUDGET)
        self.assertEqual(core.context_budget(None), core.CONTEXT_BUDGET)


if __name__ == "__main__":
    unittest.main()
