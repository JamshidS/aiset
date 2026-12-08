"""The office should suggest the launcher only when it can be used from PATH."""

import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(
    0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src")
)

from aiset import init_team, registry  # noqa: E402


LAUNCHER = "demo-pm.cmd" if os.name == "nt" else "demo-pm"


class PMCommandTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.workspace = os.path.join(self.root, "workspace")
        self.repo = os.path.join(self.workspace, "service")
        os.makedirs(os.path.join(self.repo, ".git"))
        with open(
            os.path.join(self.repo, "pyproject.toml"), "w", encoding="utf-8"
        ) as f:
            f.write("[project]\nname = 'service'\n")
        self.bin_dir = os.path.join(self.root, "bin")
        self.old_home = os.environ.get("AISET_HOME")
        os.environ["AISET_HOME"] = os.path.join(self.root, ".aiset")

    def tearDown(self):
        if self.old_home is None:
            os.environ.pop("AISET_HOME", None)
        else:
            os.environ["AISET_HOME"] = self.old_home
        self.tmp.cleanup()

    def run_init(self, *args, on_path=True, scripts_dir_side_effect=None):
        scripts_dir_patch = (
            patch.object(registry, "scripts_dir", side_effect=scripts_dir_side_effect)
            if scripts_dir_side_effect is not None
            else patch.object(
                registry, "scripts_dir", return_value=(self.bin_dir, on_path)
            )
        )
        with (
            patch.object(
                sys, "argv", ["aiset-init", self.workspace, "--team", "Demo", *args]
            ),
            scripts_dir_patch,
            patch("builtins.print"),
        ):
            init_team.main()
        roster_path = os.path.join(self.workspace, ".claude", "team", "roster.json")
        with open(roster_path, encoding="utf-8") as f:
            return json.load(f)

    def test_launcher_on_path_sets_the_roster_command(self):
        roster = self.run_init()

        self.assertEqual(roster["pmCommand"], "demo-pm")
        self.assertTrue(os.path.isfile(os.path.join(self.bin_dir, LAUNCHER)))

    def test_no_launcher_preserves_an_existing_pm_command(self):
        team_dir = os.path.join(self.workspace, ".claude", "team")
        os.makedirs(team_dir)
        with open(os.path.join(team_dir, "roster.json"), "w", encoding="utf-8") as f:
            json.dump({"team": "Demo", "pmCommand": "custom-pm", "members": []}, f)

        roster = self.run_init(
            "--no-launcher",
            scripts_dir_side_effect=AssertionError("launcher should be skipped"),
        )

        self.assertEqual(roster["pmCommand"], "custom-pm")

    def test_launcher_off_path_keeps_the_existing_command(self):
        roster = self.run_init(on_path=False)

        self.assertEqual(roster["pmCommand"], "claude --agent pm")
        self.assertTrue(os.path.isfile(os.path.join(self.bin_dir, LAUNCHER)))

    def test_foreign_launcher_name_keeps_the_existing_command(self):
        os.makedirs(self.bin_dir)
        with open(os.path.join(self.bin_dir, LAUNCHER), "w", encoding="utf-8") as f:
            f.write("another command\n")

        roster = self.run_init()

        self.assertEqual(roster["pmCommand"], "claude --agent pm")

    def seed_roster(self, **fields):
        team_dir = os.path.join(self.workspace, ".claude", "team")
        os.makedirs(team_dir)
        with open(os.path.join(team_dir, "roster.json"), "w", encoding="utf-8") as f:
            json.dump({"team": "Demo", "members": [], **fields}, f)

    def test_a_roster_saved_with_a_bom_is_still_read(self):
        team_dir = os.path.join(self.workspace, ".claude", "team")
        os.makedirs(team_dir)
        # PowerShell 5.1's Set-Content -Encoding utf8 writes a BOM
        with open(os.path.join(team_dir, "roster.json"), "w", encoding="utf-8-sig") as f:
            json.dump({"team": "Demo", "pmCommand": "custom-pm", "members": []}, f)

        roster = self.run_init("--no-launcher")

        self.assertEqual(roster["pmCommand"], "custom-pm")

    def test_custom_pm_command_survives_a_rerun(self):
        self.seed_roster(pmCommand="claude --agent pm --model opus")

        roster = self.run_init()

        self.assertEqual(roster["pmCommand"], "claude --agent pm --model opus")

    def test_team_rename_updates_the_launcher_command(self):
        self.seed_roster(team="Old Name", pmCommand="old-name-pm")

        roster = self.run_init()

        self.assertEqual(roster["pmCommand"], "demo-pm")


class ReportFormatTest(unittest.TestCase):
    """#91: agent reports are compact, and STATUS stays the last instruction of the report section."""

    setUp = PMCommandTest.setUp
    tearDown = PMCommandTest.tearDown
    run_init = PMCommandTest.run_init

    def agent_files(self):
        self.run_init()
        agents = os.path.join(self.workspace, ".claude", "agents")
        out = {}
        for name in os.listdir(agents):
            with open(os.path.join(agents, name), encoding="utf-8") as f:
                out[name[:-3]] = f.read()
        return out

    def test_reporting_agents_get_the_compact_block_and_status_stays_last(self):
        files = self.agent_files()
        reporters = {k: v for k, v in files.items() if k != "pm"}
        self.assertIn("tester", reporters)
        self.assertIn("integration-checker", reporters)
        self.assertGreaterEqual(len(reporters), 3)  # plus at least one engineer
        for name, text in reporters.items():
            with self.subTest(agent=name):
                section = text.split("## Report\n", 1)[1].split("\n## ", 1)[0]
                self.assertIn("How to write it:", section)
                self.assertIn("Lead with the result", section)
                self.assertIn("never the payload", section)
                self.assertLess(section.index("How to write it:"), section.rindex("STATUS:"))
                tail = section[section.rindex("STATUS:"):]
                self.assertNotIn("How to write it", tail)

    def test_pm_expects_the_format_and_keeps_the_status_rule(self):
        pm = self.agent_files()["pm"]
        reports = pm.split("## Reports\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("Expect that format.", reports)
        self.assertIn("STATUS: <value>", reports)


if __name__ == "__main__":
    unittest.main()
