"""The offices running right now, so a second office can find the first and `aiset --list` can show them.

  <home>/running/<pid>.json   {"pid": 1234, "workspace": "C:/work/shop", "team": "shop",
                               "port": 8765, "url": "http://127.0.0.1:8765", "started": "..."}

An office writes its entry when it starts and removes it on exit. A crash (or, on Windows, closing the
terminal tab) leaves the file behind, so reading skips entries whose pid is dead and deletes them. A
pid can be reused by an unrelated process, so find() also asks the office itself over HTTP before it
trusts an entry. No side effects on import.
"""
import ctypes
import datetime
import functools
import glob
import http.client
import json
import os

from . import registry
from .atomic import write_text_atomic

_STILL_ACTIVE = 259
_ERROR_ACCESS_DENIED = 5
_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROBE_TIMEOUT = 1.5  # seconds an office gets to answer find()'s check


def _dir():
    return os.path.join(registry.home(), "running")


def _key(path):
    return os.path.normcase(os.path.realpath(path))


@functools.lru_cache(maxsize=None)
def _kernel32():
    """A private kernel32 handle (Windows only) with typed functions, so no other code's settings on the
    shared ctypes.windll leak in, and with use_last_error so ctypes.get_last_error() is reliable."""
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k.OpenProcess.restype = wintypes.HANDLE
    k.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
    k.GetExitCodeProcess.restype = wintypes.BOOL
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    k.CloseHandle.restype = wintypes.BOOL
    return k


def pid_alive(pid):
    """True if a process with this pid exists. Works on Windows, where os.kill(pid, 0) would kill it."""
    if pid <= 0:
        return False
    if os.name == "nt":
        if pid > 0xFFFFFFFF:  # not a Windows pid (a DWORD)
            return False
        from ctypes import wintypes
        kernel32 = _kernel32()
        handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return ctypes.get_last_error() == _ERROR_ACCESS_DENIED  # exists, but not ours
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == _STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def register(workspace, team, port):
    """Record this office. Returns the entry's path, to pass to unregister()."""
    url = f"http://127.0.0.1:{port}"
    entry = {
        "pid": os.getpid(),
        "workspace": os.path.abspath(workspace) if workspace else "",
        "team": team,
        "port": port,
        "url": url,
        "started": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    os.makedirs(_dir(), exist_ok=True)
    path = os.path.join(_dir(), f"{os.getpid()}.json")
    write_text_atomic(path, json.dumps(entry, indent=2, ensure_ascii=False) + "\n", newline="\n")
    return path


def unregister(path):
    try:
        os.remove(path)
    except OSError:
        pass  # already gone (another office cleaned it up) or not ours to delete: nothing to do


def running(check=False):
    """The offices that are still alive, oldest first. Entries of dead processes are deleted, and with
    check=True so are entries whose office doesn't answer on its port (see answers())."""
    found = []
    for path in glob.glob(os.path.join(_dir(), "*.json")):
        try:
            with open(path, encoding="utf-8-sig") as f:
                entry = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(entry, dict):
            continue
        pid = entry.get("pid")
        if not isinstance(pid, int) or not pid_alive(pid) or (check and not answers(entry)):
            unregister(path)
            continue
        entry["_file"] = path
        found.append(entry)
    return sorted(found, key=lambda e: str(e.get("started", "")))


def answers(entry, timeout=PROBE_TIMEOUT):
    """True if the office in this entry answers on its port: GET /api/settings with the Host header the
    office accepts, a 200 with JSON, and (when the entry names one) the same workspace. A pid that was
    reused by an unrelated process, or a port now held by another office, fails this check."""
    port = entry.get("port")
    if not isinstance(port, int) or not 0 < port < 65536:
        return False
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        conn.request("GET", "/api/settings", headers={"Host": f"127.0.0.1:{port}", "Accept": "application/json"})
        resp = conn.getresponse()
        if resp.status != 200:
            return False
        data = json.loads(resp.read().decode("utf-8", "replace"))
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        conn.close()
    if not isinstance(data, dict):
        return False
    paths = data.get("paths") if isinstance(data.get("paths"), dict) else {}
    want, got = entry.get("workspace") or "", paths.get("workspace") or ""
    if want or got:
        return bool(want and got) and _key(want) == _key(got)
    return True


def find(workspace):
    """The running office for this workspace folder (normalised compare), or None.

    An entry whose office doesn't answer (see answers()) is stale: it is deleted and the search goes on."""
    if not workspace:
        return None
    key = _key(workspace)
    for entry in running():
        if entry.get("workspace") and _key(entry["workspace"]) == key:
            if answers(entry):
                return entry
            unregister(entry["_file"])
    return None
