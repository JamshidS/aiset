"""The office's own settings (layout, time windows), kept in <team>/settings.json, and the
roster edits the Settings page makes.

The team itself (names, roles, colours, duties, models) stays in roster.json, where init_team.py
and the agent files already read it; this module only validates what the page sends.
"""
import copy
import json
import os
import re

from .atomic import write_text_atomic
from . import workspace

PATH = workspace.TEAM + "/settings.json"

DEFAULTS = {
    "hours": 12,          # office time window
    "brainDays": 30,      # how far back the Brain looks
    "ui": {
        "view": "iso",                                                  # iso | classic
        "tabs": {"board": True, "boards": True, "feed": True},          # side-panel tabs
        "defaultTab": "board",
        "rooms": {"lounge": True, "qa": True, "infra": True, "bench": True},
        "pages": {"brain": True, "architecture": True},
        "sidePanel": True,
        "stats": True,      # token and cost pills in the top bar
        "hint": True,       # "talk to your PM" line under the side panel
        "beams": True,      # assignment lines from the PM to the agents
        "alert": True,      # red "needs you" banner
    },
}

# what an agent file's `model:` line accepts: an alias or a full model id
MODELS = [
    {"id": "", "label": "Default", "note": "Claude Code decides (usually the same model as the session)"},
    {"id": "inherit", "label": "Inherit", "note": "the model of the session that assigns the work"},
    {"id": "opus", "label": "Opus", "note": "hardest design and debugging work"},
    {"id": "sonnet", "label": "Sonnet", "note": "everyday feature work"},
    {"id": "haiku", "label": "Haiku", "note": "lookups and mechanical edits, cheapest"},
    {"id": "fable", "label": "Fable", "note": "the newest frontier model"},
]
MODEL_RE = re.compile(r"^[a-z0-9][a-z0-9.\-\[\]]{0,63}$")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

# The text fields: limits, and the characters that would break the agent files' YAML or Markdown. TEXT and CONTROL
# are in the page's payload, so it refuses the same text before sending it.
TEXT = {
    "team": {"label": "Team name", "max": 60, "forbidden": '"\\`<>|*'},
    "pmCommand": {"label": "PM command", "max": 160, "forbidden": ""},  # only shown, never in an agent file
    "name": {"label": "name", "max": 40, "forbidden": '"\\`<>|*·'},  # sync_names finds the old name up to the first " · "
    "role": {"label": "role", "max": 60, "forbidden": '"\\`<>|*'},
    "duty": {"label": "duty", "max": 400, "forbidden": "|<"},  # plain Markdown, and a cell of the PM's team table
}
# a JavaScript regex too: control characters, line separators, and what UTF-8 or YAML has no room for
CONTROL = r"[\x00-\x1f\x7f-\x9f\u2028\u2029\ud800-\udfff\ufffe\uffff]"
# what JavaScript's trim() removes, so the page and the API store the same; str.strip() takes other characters
SPACE = "\t\n\v\f\r \u00a0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"


def _merge(base, over):
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if k not in base:
            continue  # unknown keys are dropped, so a typo can't break the pages
        if isinstance(base[k], dict):
            out[k] = _merge(base[k], v if isinstance(v, dict) else {})
        elif isinstance(base[k], bool):
            out[k] = bool(v)
        elif isinstance(base[k], (int, float)) and not isinstance(v, bool) and isinstance(v, (int, float)):
            out[k] = v
        elif isinstance(base[k], str) and isinstance(v, str):
            out[k] = v
    return out


def _clean(s):
    s = _merge(DEFAULTS, s)
    s["hours"] = min(24 * 30, max(0.25, float(s["hours"])))
    s["brainDays"] = min(365, max(1, float(s["brainDays"])))
    ui = s["ui"]
    if ui["view"] not in ("iso", "classic"):
        ui["view"] = "iso"
    shown = [t for t, on in ui["tabs"].items() if on]
    if ui["defaultTab"] not in shown:
        ui["defaultTab"] = shown[0] if shown else "board"
    return s


def load():
    try:
        with open(PATH, encoding="utf-8-sig") as f:
            return _clean(json.load(f))
    except (OSError, ValueError):
        return _clean({})


def save(patch):
    """Merge patch into the stored settings and write them; returns the new settings."""
    cur = load()
    new = _clean(_merge(cur, patch))
    os.makedirs(os.path.dirname(PATH), exist_ok=True)
    write_text_atomic(PATH, json.dumps(new, indent=2), newline="\n")
    return new


def _text(v, field, who=""):
    """v without the whitespace around it, otherwise as sent; raises ValueError when it can't be stored like that.

    settings.html's refused() makes the same checks, with the same messages."""
    rule = TEXT[field]
    what = who + rule["label"]
    if not isinstance(v, str):
        raise ValueError(f"{what} must be text")
    v = v.strip(SPACE)
    if not v:
        raise ValueError(f"{what} can't be empty")
    visible = [c for c in dict.fromkeys(v) if c in rule["forbidden"]]
    control = [f"U+{ord(c):04X}" for c in dict.fromkeys(re.findall(CONTROL, v))]
    if visible or control:
        raise ValueError(f"{what} can't contain {' '.join(visible + control)}" + (" (line break, tab or control character)" if control else ""))
    if len(v) > rule["max"]:
        raise ValueError(f"{what} is {len(v)} characters long, the limit is {rule['max']}")
    return v


def apply_roster(roster, edit):
    """A copy of roster with the Settings page's edits; raises ValueError on bad input.

    Only these fields change: team, pmCommand, and per existing member name, role, color, duty, model.
    Members are matched by id; ids, zones, repos and knowledge files stay as init_team.py wrote them.
    """
    if not isinstance(edit, dict):
        raise ValueError("roster edit must be an object")
    out = copy.deepcopy(roster)
    if not isinstance(out, dict) or not isinstance(out.get("members"), list):
        raise ValueError("roster must be an object with a 'members' list")
    if "team" in edit:
        out["team"] = _text(edit["team"], "team")
    if "pmCommand" in edit:
        out["pmCommand"] = _text(edit["pmCommand"], "pmCommand")
    by_id = {m["id"]: m for m in out["members"] if isinstance(m, dict) and "id" in m}
    # messages name an agent as it's stored now, also when the same edit renames it
    names = {i: str(m.get("name") or "").strip() or i for i, m in by_id.items()}
    members = edit.get("members")
    if members is not None and not isinstance(members, list):
        raise ValueError("members must be a list")
    for e in members or []:
        if not isinstance(e, dict):
            raise ValueError("each member edit must be an object")
        if not isinstance(e.get("id"), str):
            raise ValueError("each member edit needs a string 'id'")
        m = by_id.get(e.get("id"))
        if m is None:
            raise ValueError(f"unknown agent {e.get('id')!r}")
        who = names[e["id"]] + ": "
        for field in ("name", "role", "duty"):
            if field in e:
                m[field] = _text(e[field], field, who)
        if "color" in e:
            if not COLOR_RE.match(str(e["color"])):
                raise ValueError(f"{who}colour must look like #22c55e")
            m["color"] = e["color"].lower()
        if "model" in e:
            model = str(e["model"] or "").strip().lower()
            if model and not MODEL_RE.match(model):
                raise ValueError(f"{who}{model!r} isn't a model alias or id")
            if model:
                m["model"] = model
            else:
                m.pop("model", None)
    return out


def agent_files(roster):
    """Per member: whether its agent file exists, the model it has now, and whether init_team regenerates it."""
    out = {}
    for m in roster["members"]:
        path = os.path.join(workspace.AGENTS, m["id"] + ".md")
        try:
            with open(path, encoding="utf-8") as f:
                text = f.read()
        except OSError:
            out[m["id"]] = {"exists": False}
            continue
        front = re.match(r"^---\r?\n(.*?)\r?\n---", text, re.S)
        model = re.search(r"^model:\s*(.+?)\s*$", front.group(1), re.M) if front else None
        out[m["id"]] = {"exists": True, "path": workspace.norm(path), "model": model.group(1) if model else "",
                        "generated": "<!-- generated by " in text}
    return out
