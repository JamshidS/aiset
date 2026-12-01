"""Running offices: each office records itself under AISET_HOME, dead pids and stale records are skipped,
a busy port moves on, main() lists offices and reopens a running one, and the launcher sets the tab title."""
import io
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
import unittest.mock
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))

from aiset import registry, running, server  # noqa: E402


def dead_pid():
    """The pid of a process that has already exited."""
    proc = subprocess.Popen([sys.executable, "-c", "pass"])
    proc.wait()
    return proc.pid


def free_port():
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    probe.bind(("127.0.0.1", 0))
    port = probe.getsockname()[1]
    probe.close()
    return port


class FakeOffice:
    """A tiny HTTP server that answers GET /api/settings the way an office of `workspace` does, and only
    when the Host header names it (like the real office's _host_ok). Records the Host headers it saw."""

    def __init__(self, workspace, status=200):
        self.status, self.hosts = status, []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                outer.hosts.append(self.headers.get("Host"))
                ok = self.path == "/api/settings" and self.headers.get("Host") == f"127.0.0.1:{outer.port}"
                body = json.dumps({"paths": {"workspace": workspace}}).encode()
                self.send_response(outer.status if ok else 403)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass  # keep the test output clean

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class HomeTestCase(unittest.TestCase):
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


class RunningTest(HomeTestCase):
    def workspace(self, name):
        ws = os.path.join(self.root, name)
        os.makedirs(ws, exist_ok=True)
        return ws

    def office(self, workspace, **kw):
        fake = FakeOffice(workspace, **kw)
        self.addCleanup(fake.close)
        return fake

    def test_register_lists_and_unregister_removes(self):
        ws = self.workspace("shop")
        path = running.register(ws, "shop", 8765)
        self.assertTrue(os.path.isfile(path))
        with open(path, encoding="utf-8") as f:
            entry = json.load(f)
        self.assertEqual((entry["pid"], entry["team"], entry["port"]), (os.getpid(), "shop", 8765))
        self.assertEqual(entry["url"], "http://127.0.0.1:8765")
        self.assertEqual([e["team"] for e in running.running()], ["shop"])
        running.unregister(path)
        self.assertFalse(os.path.exists(path))
        self.assertEqual(running.running(), [])

    def test_dead_pid_is_skipped_and_cleaned_up(self):
        stale = os.path.join(os.environ["AISET_HOME"], "running", "stale.json")
        os.makedirs(os.path.dirname(stale))
        with open(stale, "w", encoding="utf-8") as f:
            json.dump({"pid": dead_pid(), "team": "old", "workspace": "", "port": 8766, "url": "x"}, f)
        live = running.register(self.workspace("blog"), "blog", 8767)
        self.assertEqual([e["team"] for e in running.running()], ["blog"])
        self.assertFalse(os.path.exists(stale))
        running.unregister(live)

    def test_find_matches_workspace_by_normalised_path(self):
        ws = self.workspace("shop")
        fake = self.office(ws)
        path = running.register(ws, "shop", fake.port)
        self.assertEqual(running.find(ws)["port"], fake.port)
        self.assertEqual(running.find(os.path.join(ws, "..", "shop"))["port"], fake.port)
        self.assertIsNone(running.find(self.workspace("other")))
        self.assertIsNone(running.find(""))
        self.assertEqual(fake.hosts[0], f"127.0.0.1:{fake.port}")  # the Host header the office accepts
        running.unregister(path)

    def test_reused_pid_with_nothing_on_the_port_is_stale_and_deleted(self):
        # Windows: the tab was closed (no cleanup) and the pid now belongs to an unrelated live process
        # (here this test's own pid). Nothing answers on the port, so find() must not report an office.
        ws = self.workspace("shop")
        path = running.register(ws, "shop", free_port())
        self.assertIsNone(running.find(ws))
        self.assertFalse(os.path.exists(path))

    def test_port_now_held_by_another_workspaces_office_is_stale(self):
        ws = self.workspace("shop")
        fake = self.office(self.workspace("blog"))
        path = running.register(ws, "shop", fake.port)
        self.assertIsNone(running.find(ws))
        self.assertFalse(os.path.exists(path))

    def test_office_that_answers_with_an_error_is_stale(self):
        ws = self.workspace("shop")
        fake = self.office(ws, status=500)
        path = running.register(ws, "shop", fake.port)
        self.assertIsNone(running.find(ws))
        self.assertFalse(os.path.exists(path))

    def test_running_with_check_drops_records_that_do_not_answer(self):
        live_ws = self.workspace("blog")
        fake = self.office(live_ws)
        live = running.register(live_ws, "blog", fake.port)
        stale = os.path.join(os.path.dirname(live), "1.json")
        with open(stale, "w", encoding="utf-8") as f:  # the pid of a live process, a port with nothing on it
            json.dump({"pid": os.getpid(), "team": "shop", "workspace": self.workspace("shop"),
                       "port": free_port(), "url": "x", "started": "0"}, f)
        self.assertEqual(len(running.running()), 2)  # the pid check alone can't tell
        self.assertEqual([e["team"] for e in running.running(check=True)], ["blog"])
        self.assertFalse(os.path.exists(stale))
        running.unregister(live)

    def test_pid_alive(self):
        self.assertTrue(running.pid_alive(os.getpid()))
        self.assertFalse(running.pid_alive(dead_pid()))
        self.assertFalse(running.pid_alive(0))
        self.assertFalse(running.pid_alive(-1))

    def test_corrupt_entry_is_ignored(self):
        folder = os.path.join(os.environ["AISET_HOME"], "running")
        os.makedirs(folder)
        with open(os.path.join(folder, "broken.json"), "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertEqual(running.running(), [])


class PortTest(HomeTestCase):
    def occupy(self):
        """A socket that holds a port, as another office would. Returns (socket, port)."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        sock.listen(1)
        self.addCleanup(sock.close)
        return sock, sock.getsockname()[1]

    def test_default_port_busy_moves_to_a_free_one(self):
        _, busy = self.occupy()
        with unittest.mock.patch.object(server, "DEFAULT_PORT", busy):
            httpd = server.bind_office(None)
            self.addCleanup(httpd.server_close)
        self.assertNotEqual(httpd.server_address[1], busy)
        self.assertGreater(httpd.server_address[1], 0)

    def test_all_fallback_ports_busy_lets_the_system_pick(self):
        _, busy = self.occupy()
        with unittest.mock.patch.object(server, "DEFAULT_PORT", busy), \
                unittest.mock.patch.object(server, "PORT_TRIES", 1):
            httpd = server.bind_office(None)
            self.addCleanup(httpd.server_close)
        self.assertNotIn(httpd.server_address[1], (busy, 0))

    def test_explicit_busy_port_still_fails(self):
        _, busy = self.occupy()
        with self.assertRaises(OSError):
            server.bind_office(busy)

    def test_free_default_port_is_used(self):
        free = free_port()
        with unittest.mock.patch.object(server, "DEFAULT_PORT", free):
            httpd = server.bind_office(None)
            self.addCleanup(httpd.server_close)
        self.assertEqual(httpd.server_address[1], free)


class MainTest(HomeTestCase):
    """server.main(): --list and the "already running" path. Starting a server here is a failure."""

    def run_main(self, *argv):
        out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")  # main() calls sys.stdout.reconfigure
        with unittest.mock.patch.object(sys, "argv", ["aiset", *argv]), \
                unittest.mock.patch.object(sys, "stdout", out), \
                unittest.mock.patch.object(server, "bind_office", side_effect=AssertionError("started an office")), \
                unittest.mock.patch.object(server.webbrowser, "open") as browser:
            server.main()
            out.flush()
            text = out.buffer.getvalue().decode("utf-8")
        return text, browser

    def test_list_prints_every_running_office(self):
        offices = [{"team": "shop", "workspace": "C:/work/shop", "url": "http://127.0.0.1:8765"},
                   {"team": "blog", "workspace": "", "url": "http://127.0.0.1:8766"}]
        with unittest.mock.patch.object(running, "running", return_value=offices) as listed:
            text, browser = self.run_main("--list")
        listed.assert_called_once_with(check=True)  # stale records are checked over HTTP and dropped
        self.assertIn("shop  C:/work/shop  http://127.0.0.1:8765", text)
        self.assertIn("blog  (the original ~/.claude team)  http://127.0.0.1:8766", text)
        browser.assert_not_called()

    def test_list_with_nothing_running(self):
        with unittest.mock.patch.object(running, "running", return_value=[]):
            text, _ = self.run_main("--list")
        self.assertIn("No aiset office is running.", text)

    def already_running(self, *argv):
        existing = {"team": "shop", "url": "http://127.0.0.1:8770", "port": 8770}
        with unittest.mock.patch.object(server, "reload_roster", return_value={"team": "shop"}), \
                unittest.mock.patch.object(server.workspace, "WORKSPACE", self.root), \
                unittest.mock.patch.object(running, "find", return_value=existing) as find:
            text, browser = self.run_main(*argv)
        find.assert_called_once_with(self.root)
        self.assertIn("the shop office is already running at http://127.0.0.1:8770", text)
        return browser

    def test_already_running_opens_that_office_instead_of_starting_one(self):
        self.already_running().assert_called_once_with("http://127.0.0.1:8770")

    def test_already_running_with_no_browser_only_prints(self):
        self.already_running("--no-browser").assert_not_called()


class LauncherTitleTest(unittest.TestCase):
    def launcher(self, team):
        with tempfile.TemporaryDirectory() as tmp:
            ws = os.path.join(tmp, "ws")
            os.makedirs(ws)
            path = registry.write_launcher(team, ws, os.path.join(tmp, "bin"))
            with open(path, encoding="utf-8", newline="") as f:
                return f.read()

    def test_launcher_sets_the_tab_title_and_stops_claude_overwriting_it(self):
        text = self.launcher("Intercom")
        self.assertIn("CLAUDE_CODE_DISABLE_TERMINAL_TITLE=1", text)
        self.assertIn("Intercom", text.split("claude --agent pm")[0].split("CLAUDE_CODE")[0])
        self.assertLess(text.index("CLAUDE_CODE_DISABLE_TERMINAL_TITLE"), text.index("claude --agent pm"))

    def test_control_characters_in_the_team_name_stay_out_of_the_title(self):
        text = self.launcher("sh\x1b]0;evil\x07op")
        title = [line for line in text.splitlines() if line.startswith(("title ", "printf "))]
        self.assertEqual(len(title), 1, text)
        self.assertNotIn("\x1b", title[0])
        self.assertNotIn("\x07", title[0])
        self.assertIn("sh]0;evilop", title[0])

    @unittest.skipIf(os.name == "nt", "the POSIX launcher is only written off Windows")
    def test_posix_title_is_one_quoted_printf_argument(self):
        text = self.launcher("my team's")
        self.assertIn("printf '\\033]0;%s\\007' 'my team'\"'\"'s'\n", text)


if __name__ == "__main__":
    unittest.main()
