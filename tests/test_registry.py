"""Registry: aiset-init remembers each team, so the office and the <team>-pm launcher work from any folder."""
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from aiset import registry  # noqa: E402


def make_workspace(root, name):
    ws = os.path.join(root, name)
    os.makedirs(os.path.join(ws, ".claude", "team"))
    with open(os.path.join(ws, ".claude", "team", "roster.json"), "w") as f:
        f.write('{"team": "%s", "members": []}' % name)
    return ws


class RegistryTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.old_home = os.environ.get("AISET_HOME")
        os.environ["AISET_HOME"] = os.path.join(self.root, "aiset-home")

    def tearDown(self):
        if self.old_home is None:
            os.environ.pop("AISET_HOME", None)
        else:
            os.environ["AISET_HOME"] = self.old_home
        self.tmp.cleanup()

    def test_register_newest_first_without_duplicates(self):
        shop, blog = make_workspace(self.root, "shop"), make_workspace(self.root, "blog")
        registry.register("Shop", shop)
        registry.register("Blog", blog)
        registry.register("Shop", shop)  # again: moves to the front, still once
        self.assertEqual([w["team"] for w in registry.workspaces()], ["Shop", "Blog"])

    def test_lookup_by_team_name_or_slug(self):
        ws = make_workspace(self.root, "bean")
        registry.register("Bean Board", ws)
        self.assertEqual(registry.lookup("bean board"), ws)
        self.assertEqual(registry.lookup("bean-board"), ws)
        self.assertIsNone(registry.lookup("nope"))
        self.assertEqual(registry.resolve("Bean Board"), ws)
        self.assertEqual(registry.resolve(ws), os.path.abspath(ws))

    def test_workspaces_without_a_team_are_dropped(self):
        ws = make_workspace(self.root, "gone")
        registry.register("gone", ws)
        os.remove(os.path.join(ws, ".claude", "team", "roster.json"))
        self.assertEqual(registry.workspaces(), [])

    def run_init(self, *args):
        script = os.path.join(os.path.dirname(registry.__file__), "init_team.py")
        env = dict(os.environ, PATH=self.root)
        return subprocess.run([sys.executable, script, *args], env=env, cwd=self.root,
                              capture_output=True, text=True, encoding="utf-8", check=False)

    def test_list_registered_teams_newest_first(self):
        self.assertIn("No registered teams", self.run_init("--list").stdout)
        older = make_workspace(self.root, "older")
        newer = make_workspace(self.root, "newer")
        registry.register("Old team", older)
        registry.register("New team", newer)
        result = self.run_init("--list")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.splitlines(), [f"New team\t{newer}", f"Old team\t{older}"])

    def test_forget_removes_only_the_registration_and_its_launcher(self):
        ws = make_workspace(self.root, "shop")
        blog = make_workspace(self.root, "blog")
        registry.register("My Shop", ws)
        registry.register("Blog", blog)
        launcher = registry.write_launcher("My Shop", ws, os.path.join(registry.home(), "bin"))
        result = self.run_init("--forget", "my-shop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertFalse(os.path.exists(launcher))
        self.assertIsNone(registry.lookup("My Shop"))
        self.assertEqual(registry.lookup("Blog"), blog)
        self.assertEqual(registry.enclosing(ws), ws)

    def test_forget_keeps_foreign_command_and_rejects_unknown_team(self):
        registry.register("Shop", make_workspace(self.root, "shop"))
        folder = os.path.join(registry.home(), "bin")
        os.makedirs(folder)
        path = os.path.join(folder, "shop-pm.cmd" if os.name == "nt" else "shop-pm")
        with open(path, "w") as f:
            f.write("another program")
        self.assertNotEqual(self.run_init("--forget", "unknown").returncode, 0)
        self.assertIsNotNone(registry.lookup("Shop"))
        self.assertEqual(self.run_init("--forget", "SHOP").returncode, 0)
        self.assertIsNone(registry.lookup("Shop"))
        with open(path) as f:
            self.assertEqual(f.read(), "another program")

    def test_forget_rejects_an_ambiguous_name(self):
        for folder in ("first", "second"):
            registry.register("Shop", make_workspace(self.root, folder))
        self.assertNotEqual(self.run_init("--forget", "shop").returncode, 0)
        self.assertEqual(len(registry.workspaces()), 2)

    def test_forget_keeps_shared_launcher_and_unavailable_registration(self):
        first = make_workspace(self.root, "first")
        second = make_workspace(self.root, "second")
        registry.register("My Shop", first)
        registry.register("My.Shop", second)
        launcher = registry.write_launcher("My.Shop", second, os.path.join(registry.home(), "bin"))
        roster = os.path.join(second, ".claude", "team", "roster.json")
        os.rename(roster, roster + ".bak")
        self.assertEqual(self.run_init("--forget", "My Shop").returncode, 0)
        os.rename(roster + ".bak", roster)
        self.assertEqual(registry.lookup("My.Shop"), second)
        self.assertTrue(os.path.isfile(launcher))

    def test_enclosing_walks_up(self):
        ws = make_workspace(self.root, "shop")
        deep = os.path.join(ws, "api", "app")
        os.makedirs(deep)
        self.assertEqual(registry.enclosing(deep), os.path.abspath(ws))
        self.assertIsNone(registry.enclosing(self.root))


class LauncherTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bin = os.path.join(self.tmp.name, "bin")
        self.ws = os.path.join(self.tmp.name, "my shop")
        os.makedirs(self.ws)

    def tearDown(self):
        self.tmp.cleanup()

    def test_writes_a_launcher_that_starts_the_pm_in_the_workspace(self):
        path = registry.write_launcher("My Shop", self.ws, self.bin)
        self.assertEqual(os.path.basename(path), "my-shop-pm.cmd" if os.name == "nt" else "my-shop-pm")
        with open(path, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("claude --agent pm", text)
        self.assertIn(self.ws, text)

    def test_rewrites_its_own_launcher_but_not_a_foreign_command(self):
        first = registry.write_launcher("shop", self.ws, self.bin)
        self.assertEqual(registry.write_launcher("shop", self.ws, self.bin), first)
        with open(first, "w") as f:
            f.write("someone else's tool\n")
        self.assertIsNone(registry.write_launcher("shop", self.ws, self.bin))

    @unittest.skipUnless(os.name == "nt", "cmd.exe launcher")
    def test_cmd_launcher_changes_into_the_workspace(self):
        # a stand-in claude.cmd that prints the folder it was started in and its arguments
        with open(os.path.join(self.tmp.name, "claude.cmd"), "w") as f:
            f.write("@echo %CD% %*\n")
        path = registry.write_launcher("shop", self.ws, self.bin)
        env = dict(os.environ, PATH=self.tmp.name + os.pathsep + os.environ["PATH"])
        out = subprocess.run(["cmd", "/c", path, "--model", "haiku"], capture_output=True, text=True, env=env,
                             cwd=self.tmp.name).stdout.strip()
        self.assertEqual(out, self.ws + " --agent pm --model haiku")


if __name__ == "__main__":
    unittest.main()
