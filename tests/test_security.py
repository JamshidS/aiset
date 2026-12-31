"""The office's HTTP surface: task ids can't leave the team folder, and other hosts can't read (DNS rebinding)."""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import unittest.mock
from html.parser import HTMLParser


sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from aiset import core, server  # noqa: E402
from aiset.server import Handler  # noqa: E402


class TaskIdTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        team = os.path.join(self.tmp.name, "team")
        self.boards, self.episodes = os.path.join(team, "tasks"), os.path.join(team, "episodes")
        os.makedirs(os.path.join(self.boards, "2026-10-18-fix-bugs"))
        os.makedirs(self.episodes)
        with open(os.path.join(team, "brief.md"), "w") as f:  # what ".." would reach from the boards folder
            f.write("not a task\n")
        with open(os.path.join(self.episodes, "2026-10-18-fix-bugs.md"), "w") as f:
            f.write("TASK: fix bugs\n")
        patches = [unittest.mock.patch.object(core, "BOARDS", self.boards), unittest.mock.patch.object(core, "EPISODES", self.episodes)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_real_task_is_found(self):
        self.assertTrue(core._board_dir("2026-10-18-fix-bugs"))
        self.assertTrue(core._board_dir("20261018-fix-bugs"))  # legacy date format
        self.assertTrue(core._episode_path("2026-10-18-fix-bugs").endswith("2026-10-18-fix-bugs.md"))

    def test_ids_that_leave_the_folder_are_refused(self):
        for bad in ("..", ".", "../..", "a/../..", "..\\..", "", ".hidden", "x\0y"):
            with self.subTest(bad=bad):
                self.assertIsNone(core._board_dir(bad))
                self.assertIsNone(core.board_detail(bad))
                self.assertIsNone(core.task_detail(None, bad))
                self.assertIsNone(core._episode_path(bad))

    def test_paths_stay_as_configured(self):
        """No symlink resolution: the folder is reported under BOARDS as configured."""
        self.assertEqual(core._board_dir("2026-10-18-fix-bugs"), os.path.join(self.boards, "2026-10-18-fix-bugs"))


class HostTest(unittest.TestCase):
    def handler(self, host, origin=None):
        h = Handler.__new__(Handler)  # no socket: only the header checks are exercised
        h.port = 8765
        h.headers = {k: v for k, v in (("Host", host), ("Origin", origin)) if v is not None}
        return h

    def test_reads_need_this_servers_host(self):
        for host in ("127.0.0.1:8765", "localhost:8765", "LocalHost:8765", "localhost.:8765"):
            with self.subTest(host=host):
                self.assertTrue(self.handler(host)._host_ok())
        for host in ("evil.example:8765", "127.0.0.1:9999", "localhost.evil.example:8765", "127.0.0.1", "", None):
            with self.subTest(host=host):
                self.assertFalse(self.handler(host)._host_ok())

    def test_port_80_without_a_port_in_the_host(self):
        h = self.handler("127.0.0.1")
        h.port = 80
        self.assertTrue(h._host_ok())
        h.headers["Origin"] = "http://localhost"
        self.assertTrue(h._same_origin())

    def test_writes_also_refuse_a_foreign_origin(self):
        self.assertTrue(self.handler("127.0.0.1:8765", "http://127.0.0.1:8765")._same_origin())
        self.assertFalse(self.handler("127.0.0.1:8765", "https://evil.example")._same_origin())
        self.assertFalse(self.handler("evil.example:8765")._same_origin())


class ServerMalformedInputTest(unittest.TestCase):
    def setUp(self):
        self.handler = Handler.__new__(Handler)
        self.handler.port = 8765
        self.handler.lock = threading.Lock()
        self.handler.office = unittest.mock.MagicMock()
        self.handler.office.roster = {"team": "Test", "members": [{"id": "pm", "name": "PM"}]}
        self.sent = []
        self.handler._send = lambda code, body, ctype: self.sent.append((code, body, ctype))

    def test_brain_live_invalid_since_falls_back_to_1800(self):
        self.handler.headers = {"Host": "127.0.0.1:8765"}
        for bad_since in ("abc", "", "nan-not-a-number", "invalid", "nan", "inf", "-inf", "-100"):
            with self.subTest(since=bad_since):
                self.handler.path = f"/api/brain/live?since={bad_since}"
                self.sent.clear()
                with unittest.mock.patch("aiset.brain.live", return_value={"live": True}) as mock_live:
                    self.handler.do_GET()
                    self.assertEqual(self.sent[0][0], 200)
                    mock_live.assert_called_once_with(self.handler.office, self.handler.office.roster, 1800.0)

    def test_post_settings_rejects_non_object_json(self):
        self.handler.path = "/api/settings"
        self.handler.headers = {
            "Host": "127.0.0.1:8765",
            "Origin": "http://127.0.0.1:8765",
            "Content-Type": "application/json",
        }
        for bad_body in (b"[]", b'"string"', b"123", b"true"):
            with self.subTest(body=bad_body):
                self.sent.clear()
                self.handler.headers["Content-Length"] = str(len(bad_body))
                self.handler.rfile = io.BytesIO(bad_body)
                self.handler.do_POST()
                self.assertEqual(self.sent[0][0], 400)
                self.assertIn(b"body must be an object", self.sent[0][1])

    def test_post_settings_rejects_malformed_roster_or_members(self):
        self.handler.path = "/api/settings"
        self.handler.headers = {
            "Host": "127.0.0.1:8765",
            "Origin": "http://127.0.0.1:8765",
            "Content-Type": "application/json",
        }
        for payload in (
            b'{"roster": "not-an-object"}',
            b'{"roster": [1, 2]}',
            b'{"roster": {"members": "not-a-list"}}',
            b'{"roster": {"members": ["not-a-dict"]}}',
            b'{"settings": "not-an-object"}',
        ):
            with self.subTest(payload=payload):
                self.sent.clear()
                self.handler.headers["Content-Length"] = str(len(payload))
                self.handler.rfile = io.BytesIO(payload)
                self.handler.do_POST()
                self.assertEqual(self.sent[0][0], 400)

    def test_post_settings_rejects_non_string_member_id(self):
        self.handler.path = "/api/settings"
        self.handler.headers = {
            "Host": "127.0.0.1:8765",
            "Origin": "http://127.0.0.1:8765",
            "Content-Type": "application/json",
        }
        for bad_payload in (
            b'{"roster": {"members": [{"id": ["x"]}]}}',
            b'{"roster": {"members": [{"id": {"nested": 1}}]}}',
            b'{"roster": {"members": [{"id": 42}]}}',
        ):
            with self.subTest(payload=bad_payload):
                self.sent.clear()
                self.handler.headers["Content-Length"] = str(len(bad_payload))
                self.handler.rfile = io.BytesIO(bad_payload)
                self.handler.do_POST()
                self.assertEqual(self.sent[0][0], 400)
                self.assertIn(b"each member edit needs a string 'id'", self.sent[0][1])

    def test_post_settings_negative_content_length_does_not_hang(self):
        self.handler.path = "/api/settings"
        self.handler.headers = {
            "Host": "127.0.0.1:8765",
            "Origin": "http://127.0.0.1:8765",
            "Content-Type": "application/json",
            "Content-Length": "-1",
        }
        self.sent.clear()
        mock_rfile = unittest.mock.MagicMock()

        def fail_on_negative_read(size):
            if size < 0:
                self.fail(f"rfile.read called with negative size: {size}")
            return b""

        mock_rfile.read.side_effect = fail_on_negative_read
        self.handler.rfile = mock_rfile
        self.handler.settings_payload = lambda: {"ok": True}
        self.handler.do_POST()
        self.assertEqual(self.sent[0][0], 200)


    def test_a_refused_text_writes_nothing(self):
        roster = {"team": "Test", "members": [{"id": "pm", "name": "Deniz", "role": "PM"}]}
        self.handler.office.roster = roster
        body = json.dumps({"roster": {"team": "New", "members": [{"id": "pm", "role": "a|b"}]},
                           "settings": {"hours": 1}}).encode()
        self.handler.path = "/api/settings"
        self.handler.headers = {"Host": "127.0.0.1:8765", "Content-Type": "application/json", "Content-Length": str(len(body))}
        self.handler.rfile = io.BytesIO(body)
        with tempfile.TemporaryDirectory() as tmp, \
                unittest.mock.patch.object(server, "ROSTER", os.path.join(tmp, "roster.json")), \
                unittest.mock.patch.object(server.settings, "PATH", os.path.join(tmp, "settings.json")), \
                unittest.mock.patch.object(server, "reload_roster"):
            self.handler.do_POST()
            self.assertEqual(os.listdir(tmp), [])
        self.assertEqual(self.sent[0][0], 400)
        self.assertIn("Deniz: role can't contain |", json.loads(self.sent[0][1])["error"])


class PageText(HTMLParser):
    """The tags of a page, and the text inside the elements a test looks at."""

    def __init__(self, html):
        super().__init__()
        self.tags, self.open, self.text = [], [], {"title": "", "logo": "", "code": "", "script": ""}
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, attrs))
        if tag not in ("img", "link", "meta", "input", "br"):
            self.open.append("logo" if dict(attrs).get("class") == "logo" else tag)

    def handle_endtag(self, tag):
        self.open.pop()

    def handle_data(self, data):
        for part in {*self.open} & {*self.text}:
            self.text[part] += data


# Runs the functions of the office page that show the PM command, with the rest of the page stubbed.
OFFICE_HARNESS = r"""
const fs = require("fs");
const pages = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
(async () => {
  const out = [];
  for (const { script, hint } of pages) {
    const head = script.split("/* ---------- bot svg")[0];
    const body = ["memberView", "renderBoard", "renderDrawer", "drawAgent", "render"].map(n => script.match(new RegExp(`^(async )?function ${n}\\([^]*?^}`, "m"))[0]);
    const els = {};
    const element = text => {  // the page has the browser parse what it draws in a copy of the element
      const el = { textContent: text, innerHTML: "", childNodes: [], getAttribute() {}, setAttribute() {},
        cloneNode: () => ({ childNodes: [], querySelectorAll: () => [], set innerHTML(html) { el.innerHTML = html; } }) };
      return el;
    };
    const document = { querySelector: s => els[s] ??= element(s === "#hint code" ? hint : "") };
    let shown;
    try {
      shown = await new Function("document", `${head}\n${body.join("\n")}
        const drawerKey = "pm", drawerInstance = null, view = "iso", botSVG = () => "", renderTop = botSVG, renderBoards = botSVG, renderFeed = botSVG, renderIso = botSVG;
        const pm = { id: "pm", name: "Deniz", role: "PM", instances: [] };
        let shown, asking;
        S = { members: [pm], tasks: [] };
        render();
        return renderDrawer().then(() => ({ bubble: memberView(pm).bubble }));`)(document);
    } catch (e) { shown = { error: String(e) }; }
    out.push({ ...shown, html: ["#hint", "#p-board", "#d-body"].map(s => els[s]?.innerHTML || "") });
  }
  fs.writeFileSync(process.argv[3], JSON.stringify(out));
})();
"""


class PageValuesTest(unittest.TestCase):
    """The PM command and the team name are shown as stored, and can't become markup or script."""

    VALUES = [r"C:\tools\claude.exe --agent pm", r'"C:\Program Files\x\claude.exe" --agent pm', "a  'b'  `c` ${alert(1)} $& $1 \\1 \\g<0>",
              "</title></script><script>alert(1)</script><!--", '" onmouseover="x', "&amp; &lt;b&gt; &#39; &copy", "trailing \\",
              "line\nbreak\u2028\u2029", "__TEAM_NAME__ __PM_COMMAND__", "{{x}} · %s 😀"]
    PAGES = {"/": "index.html", "/brain": "brain.html", "/architecture": "architecture.html", "/settings": "settings.html"}

    def serve(self, path, team, command):
        handler = Handler.__new__(Handler)
        handler.port, handler.path, handler.headers = 8765, path, {"Host": "127.0.0.1:8765"}
        handler.office = unittest.mock.MagicMock(roster={"team": team, "pmCommand": command, "members": []})
        sent = []
        handler._send = lambda code, body, ctype: sent.append((code, body.decode("utf-8")))
        handler.do_GET()
        self.assertEqual(sent[0][0], 200)
        return sent[0][1]

    def test_pages_show_the_stored_values_and_nothing_else_changes(self):
        for path, name in self.PAGES.items():
            plain = PageText(self.serve(path, "TEAM", "COMMAND"))
            for value in self.VALUES:
                with self.subTest(page=name, value=value):
                    page = PageText(self.serve(path, value, value[::-1]))
                    self.assertEqual(page.tags, plain.tags)
                    self.assertEqual(page.text["title"], plain.text["title"].replace("TEAM", value))
                    self.assertEqual(page.text["logo"], plain.text["logo"].replace("TEAM", value))
                    self.assertEqual(page.text["code"], plain.text["code"].replace("COMMAND", value[::-1]))

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_the_office_script_shows_the_stored_pm_command(self):
        pages = [PageText(self.serve("/", "TEAM", value)).text for value in self.VALUES]
        with tempfile.TemporaryDirectory() as tmp:
            paths = [os.path.join(tmp, n) for n in ("harness.js", "in.json", "out.json")]
            for path, text in zip(paths, (OFFICE_HARNESS, json.dumps([{"script": p["script"], "hint": p["code"]} for p in pages]))):
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
            done = subprocess.run(["node", *paths], capture_output=True, text=True, encoding="utf-8")
            self.assertEqual(done.returncode, 0, done.stderr)
            with open(paths[2], encoding="utf-8") as f:
                shown = json.load(f)
        for value, run in zip(self.VALUES, shown):
            with self.subTest(value=value):
                self.assertEqual(run.get("bubble"), f"Ready when you are — run {value} to talk to me.", run)
                for html in run["html"]:
                    self.assertEqual(PageText(html).text["code"], value)
                    self.assertEqual(len(re.findall("<code", html)), 1)


class ClientDisconnectTest(unittest.TestCase):
    def handler(self, error):
        h = Handler.__new__(Handler)  # no socket: the write fails the way a closed connection does
        h.request_version, h.requestline = "HTTP/1.1", "GET /api/brain HTTP/1.1"
        h.wfile = unittest.mock.MagicMock()
        h.wfile.write.side_effect = error
        return h

    def test_a_closed_connection_is_not_an_error(self):
        for error in (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            with self.subTest(error=error.__name__):
                h = self.handler(error())
                h._send(200, b"{}", "application/json")  # must not raise
                h.wfile.write.assert_called()

    def test_other_write_errors_still_surface(self):
        with self.assertRaises(OSError):
            self.handler(OSError("disk full"))._send(200, b"{}", "application/json")


class ReloadRosterTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.roster_path = os.path.join(self.tmp.name, "roster.json")
        from aiset import sync_names, workspace
        self.addCleanup(setattr, sync_names, "AGENTS", sync_names.AGENTS)
        sync_names.AGENTS = self.tmp.name
        self.addCleanup(setattr, server, "ROSTER", server.ROSTER)
        self.addCleanup(setattr, workspace, "ROSTER", workspace.ROSTER)
        self.addCleanup(setattr, server, "_roster_mtime", server._roster_mtime)
        server.ROSTER = self.roster_path
        workspace.ROSTER = self.roster_path
        self.office = unittest.mock.MagicMock()
        self.good_roster = {"team": "Good", "members": [{"id": "pm", "name": "Deniz"}]}
        self.office.roster = self.good_roster
        with open(self.roster_path, "w", encoding="utf-8") as f:
            json.dump(self.good_roster, f)
        server.reload_roster(self.office, force=True)

    def test_reload_roster_rejects_missing_members_or_bad_member_shape(self):
        bad_shapes = [
            {"team": "Bad"},
            {"team": "Bad", "members": "not a list"},
            {"team": "Bad", "members": [{"role": "no id or name"}]},
            {"team": "Bad", "members": [{"id": "pm"}]},
            {"team": "Bad", "members": [{"name": "Deniz"}]},
            {"team": "Bad", "members": ["string"]},
        ]
        for bad in bad_shapes:
            with self.subTest(shape=bad):
                with open(self.roster_path, "w", encoding="utf-8") as f:
                    json.dump(bad, f)
                result = server.reload_roster(self.office, force=True)
                self.assertIsNone(result)
                self.assertEqual(self.office.roster, self.good_roster)

    def test_reload_roster_rejects_non_string_member_id_or_name(self):
        bad_members = [
            {"id": 123, "name": "X"},
            {"id": "pm", "name": 5},
            {"id": ["pm"], "name": "X"},
            {"id": "pm", "name": ["X"]},
            {"id": "", "name": "X"},
            {"id": "pm", "name": ""},
        ]
        for member in bad_members:
            with self.subTest(member=member):
                with open(self.roster_path, "w", encoding="utf-8") as f:
                    json.dump({"team": "Bad", "members": [member]}, f)
                result = server.reload_roster(self.office, force=True)
                self.assertIsNone(result)
                self.assertEqual(self.office.roster, self.good_roster)

    def test_reload_roster_replaces_colours_that_are_not_hex(self):
        roster = {"team": "T", "members": [
            {"id": "a", "name": "A", "color": "#22c55e"},
            {"id": "b", "name": "B", "color": "#abc"},
            {"id": "c", "name": "C", "color": "red;background:url(https://example.com/x)"},
            {"id": "d", "name": "D", "color": '#fff" onmouseover="alert(1)'},
            {"id": "e", "name": "E", "color": 5},
            {"id": "f", "name": "F"},
        ], "helpers": {"agents": {"Explore": ["Scout", "Explore agent", "#94a3b8"],
                                  "Plan": ["Archie", "Planning agent", "</style><script>alert(1)</script>"]}}}
        with open(self.roster_path, "w", encoding="utf-8") as f:
            json.dump(roster, f)
        loaded = server.reload_roster(self.office, force=True)
        colors = {m["id"]: m.get("color") for m in loaded["members"]}
        self.assertEqual(colors, {"a": "#22c55e", "b": "#abc", "c": server.FALLBACK_COLOR,
                                  "d": server.FALLBACK_COLOR, "e": server.FALLBACK_COLOR, "f": None})
        self.assertEqual(loaded["helpers"]["agents"]["Explore"][2], "#94a3b8")
        self.assertEqual(loaded["helpers"]["agents"]["Plan"][2], server.FALLBACK_COLOR)
        self.assertIs(self.office.roster, loaded)


if __name__ == "__main__":
    unittest.main()
