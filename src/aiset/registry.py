"""The teams aiset-init has made on this machine, so the office and the launchers work from any folder.

  ~/.aiset/workspaces.json   {"workspaces": [{"team": "beanboard", "path": "C:/work/beanboard", "updated": "..."}]}
  <scripts dir>/<team>-pm    a launcher: cd into the workspace, then `claude --agent pm` (.cmd on Windows)

AISET_HOME overrides ~/.aiset. This module has no side effects on import (unlike workspace.py), so
server.py can use it to pick the workspace before the other modules read their paths.
"""
import datetime
import json
import os
import re
import shlex
import shutil

from .atomic import write_text_atomic

MARKER = "aiset launcher"


def home():
    return os.environ.get("AISET_HOME") or os.path.join(os.path.expanduser("~"), ".aiset")


def _file():
    return os.path.join(home(), "workspaces.json")


def _has_team(path):
    return os.path.isfile(os.path.join(path, ".claude", "team", "roster.json"))


def enclosing(d):
    """The nearest folder at or above d that has a team, or None."""
    d = os.path.abspath(d)
    while True:
        if _has_team(d):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def _registered():
    try:
        with open(_file(), encoding="utf-8-sig") as f:
            return json.load(f).get("workspaces", [])
    except (OSError, ValueError):
        return []


def workspaces():
    """Registered workspaces that still have a team, most recently initialised first."""
    items = _registered()
    items = [w for w in items if isinstance(w, dict) and w.get("path") and _has_team(w["path"])]
    return sorted(items, key=lambda w: w.get("updated", ""), reverse=True)


def register(team, path):
    path = os.path.abspath(path)
    key = os.path.normcase(path)
    items = [w for w in workspaces() if os.path.normcase(os.path.abspath(w["path"])) != key]
    items.insert(0, {"team": team, "path": path, "updated": datetime.datetime.now().isoformat(timespec="seconds")})
    _save(items)


def _save(items):
    os.makedirs(home(), exist_ok=True)
    text = json.dumps({"workspaces": items}, indent=2, ensure_ascii=False) + "\n"
    write_text_atomic(_file(), text, newline="\n")


def lookup(name):
    """A registered workspace path by team name (or launcher slug), case-insensitive; None if unknown."""
    want = name.strip().lower()
    for w in workspaces():
        if want in (str(w.get("team", "")).lower(), slug(w.get("team", ""))):
            return w["path"]
    return None


def slug(team):
    """The launcher name stem: "Bean Board" -> "bean-board"."""
    return re.sub(r"[^a-z0-9]+", "-", str(team).lower()).strip("-") or "team"


def scripts_dir():
    """The folder aiset's own commands are in when it's on PATH, else ~/.aiset/bin (the caller says so)."""
    for cmd in ("aiset-init", "aiset", "teammap"):
        found = shutil.which(cmd)
        if found:
            return os.path.dirname(os.path.abspath(found)), True
    return os.path.join(home(), "bin"), False


def _launcher_path(team, bin_dir):
    return os.path.join(bin_dir, slug(team) + ("-pm.cmd" if os.name == "nt" else "-pm"))


def _is_launcher(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return MARKER in f.read(400)


def forget(name):
    """Remove one registration, without pruning unrelated or temporarily unavailable workspaces."""
    items = _registered()
    want = name.strip().lower()
    matches = [w for w in items if isinstance(w, dict) and isinstance(w.get("team"), str)
               and want in (w["team"].lower(), slug(w["team"]))]
    if not want or not matches:
        raise ValueError(f"No registered team named {name!r}")
    if len(matches) > 1:
        raise ValueError(f"More than one registered team matches {name!r}")

    entry = matches[0]
    items.remove(entry)
    team = entry["team"]
    # Another team may share this launcher name after punctuation is removed.
    if not any(isinstance(w, dict) and w.get("team") and slug(w["team"]) == slug(team) for w in items):
        bin_dir, _ = scripts_dir()
        target = _launcher_path(team, bin_dir)
        if not os.path.islink(target) and os.path.isfile(target) and _is_launcher(target):
            os.remove(target)
    _save(items)


def write_launcher(team, path, bin_dir):
    """Write <slug>-pm into bin_dir. Returns its path, or None when a file of ours can't be written there
    (a command of the same name that aiset didn't make is left alone)."""
    target = _launcher_path(team, bin_dir)
    path = os.path.abspath(path)
    if os.name == "nt":
        # cmd.exe runs claude.cmd here, so PowerShell's script execution policy doesn't apply;
        # setlocal gives the folder back to an interactive cmd.exe when the session ends
        # the tab shows the team name: `title` sets it, and Claude Code is told not to overwrite it
        shown = re.sub(r'[&|<>^"%\x00-\x1f\x7f]', "", team).strip() or "aiset"
        text = (f"@echo off\r\nrem {MARKER} for the {team} team's PM (made by aiset-init)\r\nsetlocal\r\n"
                f'cd /d "{path.replace("%", "%%")}" || exit /b 1\r\n'
                f"title {shown}\r\nset CLAUDE_CODE_DISABLE_TERMINAL_TITLE=1\r\nclaude --agent pm %*\r\n")
    else:
        # control characters in the team name (ESC, BEL, C1 codes) would end or hijack the title sequence
        shown = re.sub(r"[\x00-\x1f\x7f-\x9f]", "", team).strip() or "aiset"
        text = (f"#!/bin/sh\n# {MARKER} for the {team} team's PM (made by aiset-init)\n"
                f"cd {shlex.quote(path)} || exit 1\n"
                f"printf '\\033]0;%s\\007' {shlex.quote(shown)}\nexport CLAUDE_CODE_DISABLE_TERMINAL_TITLE=1\n"
                "exec claude --agent pm \"$@\"\n")
    if os.path.exists(target):
        try:
            if not _is_launcher(target):
                return None
        except OSError:
            return None
    os.makedirs(bin_dir, exist_ok=True)
    write_text_atomic(target, text, newline="")
    if os.name != "nt":
        mode = os.stat(target).st_mode
        os.chmod(target, mode | (mode & 0o444) >> 2)  # like chmod +x: executable by whoever may read it (umask decides)
    return target


def resolve(arg):
    """--workspace accepts a folder or a registered team name."""
    if os.path.isdir(arg):
        return os.path.abspath(arg)
    return lookup(arg) or os.path.abspath(arg)
