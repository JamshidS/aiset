"""aiset skills: which skills and connectors (MCP servers) each agent may use. The PM manages it as the project grows.

  aiset skills                          the team's assignments: agent, skills, connectors, why, and what they cost
  aiset skills inventory                the skills and MCP servers installed on this machine, with token estimates
  aiset skills search <words>           marketplace plugins that match, to propose installing one
  aiset skills add <agent> [--skill NAME]... [--mcp SERVER]... --why "<reason>"
  aiset skills remove <agent> [--skill NAME]... [--mcp SERVER]... [--all]
  Every command takes --json and --workspace <folder|team>.

Assignments live in roster.json ("skills" and "mcp" per member: name -> why), so every project keeps its own. The
skill library is the machine's: installed plugins (`claude plugin list`), ~/.claude/skills and <workspace>/.claude/skills.
add/remove rewrite the agent's file at once: `Skill` and `mcp__<server>` in its `tools:` line, and a short section
that names what it may use and why. Claude Code reads agent files when a session starts, so a change applies from
the next session (`/exit`, then start the PM again).

Why it is per agent: an agent with the Skill tool gets the list of every installed skill in its context on every
turn (about 85 tokens a skill), and each skill it uses adds that skill's instructions. An agent without it pays
nothing. So the PM gives skills and connectors only to the agents that need them, and takes them back when the work
moves on.
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys

if __name__ == "__main__" and not __package__:  # run as a file: python src/aiset/kit.py
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
    __package__ = "aiset"

LISTING_TOKENS = 85  # per installed skill: its name and description in the Skill tool's list, every turn
FRONT = re.compile(r"^---\r?\n(.*?)\r?\n---", re.S)


class KitError(Exception):
    """A failure printed as one line (exit 1)."""


# -- the machine's skill library and connectors -----------------------------------------------------------

def _claude(args, timeout=120):
    exe = shutil.which("claude")
    if not exe:
        raise KitError("`claude` was not found on PATH (Claude Code lists the installed plugins and MCP servers)")
    try:
        p = subprocess.run([exe, *args], capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        raise KitError(f"`claude {' '.join(args)}` took longer than {timeout}s") from None
    if p.returncode:
        raise KitError(f"`claude {' '.join(args)}` failed: {(p.stderr or p.stdout).strip()[:300]}")
    return p.stdout


def _skill_file(path):
    """(name, description, tokens when used) of one SKILL.md."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return None
    m = FRONT.match(text)
    front = m.group(1) if m else ""
    field = lambda k: (re.search(rf"^{k}:\s*(.*)$", front, re.M) or [None, ""])[1].strip().strip("\"'")
    name = field("name") or os.path.basename(os.path.dirname(path))
    return name, field("description"), len(text) // 4


def folder_skills(folder, source):
    out = []
    for path in sorted(glob.glob(os.path.join(folder, "*", "SKILL.md"))):
        info = _skill_file(path)
        if info:
            out.append({"name": info[0], "source": source, "description": info[1], "tokens": info[2]})
    return out


def plugin_skills(plugins):
    """Skills of the enabled plugins in `claude plugin list --json`; a plugin skill is called <plugin>:<skill>."""
    out = []
    for p in plugins:
        if not isinstance(p, dict) or not p.get("enabled", True) or not p.get("installPath"):
            continue
        plugin = str(p.get("id", "")).split("@")[0]
        for s in folder_skills(os.path.join(p["installPath"], "skills"), p.get("id", plugin)):
            s["name"] = f"{plugin}:{s['name']}"
            out.append(s)
    return out


def parse_mcp_list(text):
    """[{name, target, status}] from `claude mcp list`."""
    out = []
    for line in text.splitlines():
        if ": " not in line or " - " not in line or line.startswith("Checking"):
            continue
        name, rest = line.split(": ", 1)
        target, status = rest.rsplit(" - ", 1)
        out.append({"name": name.strip(), "target": target.strip(), "status": status.strip().lstrip("✔✗!- ").strip()})
    return out


def inventory(ws, mcp=True):
    from .workspace import CLAUDE_HOME
    plugins = json.loads(_claude(["plugin", "list", "--json"]) or "[]")
    skills = plugin_skills(plugins if isinstance(plugins, list) else [])
    skills += folder_skills(os.path.join(CLAUDE_HOME, "skills"), "user")
    if ws:
        skills += folder_skills(os.path.join(ws, ".claude", "skills"), "project")
    servers = parse_mcp_list(_claude(["mcp", "list"], timeout=180)) if mcp else []
    return {"skills": sorted(skills, key=lambda s: s["name"]), "mcp": servers}


def search(words, limit=10):
    """Marketplace plugins whose name or description share the most words with the query."""
    data = json.loads(_claude(["plugin", "list", "--available", "--json"], timeout=180) or "{}")
    installed = {str(p.get("id")) for p in data.get("installed", []) if isinstance(p, dict)}
    terms = [w for w in re.findall(r"\w+", " ".join(words).lower()) if len(w) > 2]
    hits = []
    for p in data.get("available", []):
        text = f"{p.get('name', '')} {p.get('description', '')}".lower()
        score = sum(text.count(t) for t in terms) + sum(3 for t in terms if t in str(p.get("name", "")).lower())
        if score:
            official = p.get("marketplaceName") == "claude-plugins-official"
            hits.append((score + (1 if official else 0), p, official))
    hits.sort(key=lambda h: -h[0])
    return [{"id": p.get("pluginId"), "installed": p.get("pluginId") in installed, "official": official,
             "description": p.get("description", "")} for _, p, official in hits[:limit]]


# -- assignments ----------------------------------------------------------------------------------------------

# Skill and connector names go into the agent file's YAML frontmatter (`tools:`) and, with their why, into its body.
# The CLI's input may come from the PM, which reads repo docs, so it is untrusted: a newline there could add a
# frontmatter key such as `hooks:`, which Claude Code runs. Same rules as team.KIT_NAME / team.CONTROL (on the
# feat/pm-led-team-setup branch); MCP server names may also hold spaces, as `claude mcp list` shows
# "claude.ai Claude Docs". Use with fullmatch: with match, `$` would accept a trailing newline.
KIT_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.:@/-]{0,99}$")
MCP_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.:@/ -]{0,99}$")
MCP_TOOL = re.compile(r"^mcp__[A-Za-z0-9_-]{1,95}$")
CONTROL = re.compile(r"[\x00-\x1f\x7f]")
UNSAFE = re.compile(r'["\\\x00-\x1f\x7f]')  # breaks a YAML line or a double-quoted value (quote, escape, newline)


def safe_name(name, mcp=False):
    """True when a skill (or, with mcp, a connector) name can go into an agent file as it is."""
    if not isinstance(name, str):
        return False
    if mcp:
        return bool(MCP_TOOL.fullmatch(name) if name.startswith("mcp__") else MCP_NAME.fullmatch(name))
    return bool(KIT_NAME.fullmatch(name))


def safe_why(why):
    return isinstance(why, str) and not UNSAFE.search(why)


def mcp_prefix(server):
    """The `tools:` entry that allows every tool of an MCP server: mcp__<name with other characters as _>.
    An mcp__ name is kept as given (one tool, or a server's prefix), with the same characters replaced."""
    if server.startswith("mcp__"):
        server = server[len("mcp__"):]
    return "mcp__" + re.sub(r"[^A-Za-z0-9_-]", "_", server)


def member(roster, who):
    for m in roster.get("members", []):
        if who in (m.get("id"), m.get("name")) or who.lower() in (str(m.get("id")).lower(), str(m.get("name")).lower()):
            return m
    ids = ", ".join(m.get("id", "?") for m in roster.get("members", []))
    raise KitError(f"no agent {who!r} in the roster (agents: {ids})")


def change(roster, who, skills=(), mcp=(), why="", remove=False, everything=False):
    """Add or remove skills and connectors of one member, in place; returns the member."""
    m = member(roster, who)
    if not remove and not why.strip():
        raise KitError("say why with --why: it goes into the agent's file and the PM's table")
    if not remove and not safe_why(why.strip()):
        raise KitError("--why must be one line without quotes (\") or backslashes")
    skills, mcp = [n.strip() for n in skills], [n.strip() for n in mcp]
    for flag, names, is_mcp in (("--skill", skills, False), ("--mcp", mcp, True)):
        for n in names:
            if not safe_name(n, mcp=is_mcp):
                raise KitError(f"{flag} {n!r} is not a valid name: letters, digits and _ . : @ / - "
                               f"({'spaces too; ' if is_mcp else ''}plugin skills as <plugin>:<skill>), one line, "
                               "at most 100 characters")
    for key, names in (("skills", skills), ("mcp", mcp)):
        current = m.get(key) if isinstance(m.get(key), dict) else {}
        if remove:
            current = {} if everything else {k: v for k, v in current.items() if k not in names}
        else:
            for n in names:
                current[n] = why.strip()
        if current:
            m[key] = current
        else:
            m.pop(key, None)
    return m


def table(roster, skill_count=None):
    """The assignments, one row per member, with the always-on cost of what each one has."""
    rows = []
    for m in roster.get("members", []):
        skills, mcp = m.get("skills") or {}, m.get("mcp") or {}
        listing = (skill_count or 0) * LISTING_TOKENS if skills else 0
        rows.append({"id": m.get("id"), "name": m.get("name"), "role": m.get("role"), "model": m.get("model") or "",
                     "skills": skills, "mcp": mcp, "listingTokens": listing})
    return rows


def render_table(rows, skill_count):
    lines = [f"{'agent':28} {'model':7} skills / connectors (why)"]
    for r in rows:
        who = f"{r['id']} ({r['name']})"[:28]
        items = [f"skill {k}: {v}" for k, v in r["skills"].items()] + [f"mcp {k}: {v}" for k, v in r["mcp"].items()]
        lines.append(f"{who:28} {r['model'] or '-':7} {items[0] if items else '-'}")
        lines += [f"{'':36} {x}" for x in items[1:]]
    with_skills = sum(1 for r in rows if r["skills"])
    if skill_count is not None:
        lines.append("")
        lines.append(f"cost: {with_skills} agent(s) have the Skill tool, each paying at least {skill_count * LISTING_TOKENS // 1000}k "
                     f"tokens per turn for the list of the {skill_count} skills installed as files (Claude Code's built-in "
                     "skills come on top), plus a skill's instructions each time it is used. Connectors add their tool "
                     "schemas to every turn. Agents with none pay nothing.")
    lines.append("changes apply from the next session (agent files are read when a session starts).")
    return "\n".join(lines)


def render_inventory(inv):
    lines = [f"skills ({len(inv['skills'])}; call a plugin skill as <plugin>:<skill>; tokens = its instructions, paid each use)"]
    for s in inv["skills"]:
        lines.append(f"  {s['name'][:44]:44} {s['tokens']:>6} tok  {s['description'][:90]}")
    lines.append("  + Claude Code's built-in skills (simplify, security-review, …) aren't files; they can be assigned by name.")
    if inv["mcp"]:
        lines += ["", "MCP servers (connectors; assign with --mcp <name>)"]
        for s in inv["mcp"]:
            lines.append(f"  {s['name'][:44]:44} {s['status'][:24]:24} {s['target'][:60]}")
    return "\n".join(lines)


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles default to cp1252
    ap = argparse.ArgumentParser(prog="aiset skills", description="Which skills and connectors each agent may use.")
    ap.add_argument("--workspace", help="a folder made by aiset-init, or its team name")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("table", help="the team's assignments (the default)")
    inv = sub.add_parser("inventory", help="installed skills and MCP servers")
    inv.add_argument("--no-mcp", action="store_true", help="skip `claude mcp list` (it checks every server, so it is slow)")
    se = sub.add_parser("search", help="marketplace plugins that match")
    se.add_argument("words", nargs="+")
    se.add_argument("--limit", type=int, default=10)
    for name in ("add", "remove"):
        p = sub.add_parser(name, help=f"{name} skills or connectors of one agent")
        p.add_argument("agent", help="agent id or name")
        p.add_argument("--skill", action="append", default=[], help="skill name (plugin skills: <plugin>:<skill>)")
        p.add_argument("--mcp", action="append", default=[], help="MCP server name as `claude mcp list` shows it, or an mcp__ prefix")
        if name == "add":
            p.add_argument("--why", default="", help="what the agent needs it for (required)")
        else:
            p.add_argument("--all", action="store_true", help="remove every skill and connector")
    # global options may also come after the subcommand
    for p in sub.choices.values():
        p.add_argument("--workspace", dest="workspace_sub", help=argparse.SUPPRESS)
        p.add_argument("--json", dest="json_sub", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    args.workspace = getattr(args, "workspace_sub", None) or args.workspace
    args.json = args.json or getattr(args, "json_sub", False)

    from . import registry
    if args.workspace:
        os.environ["AISET_WORKSPACE"] = registry.resolve(args.workspace)
    elif not (os.environ.get("AISET_WORKSPACE") or registry.enclosing(os.getcwd())):
        if args.cmd in ("add", "remove"):  # don't change some other team's agent files by guessing
            print(f"aiset skills: no workspace here; pass --workspace <folder|team> to {args.cmd} skills or connectors",
                  file=sys.stderr)
            return 1
        known = registry.workspaces()
        if known:
            os.environ["AISET_WORKSPACE"] = known[0]["path"]
    from . import workspace
    from .atomic import write_text_atomic
    out = lambda data, text: print(json.dumps(data, indent=2, ensure_ascii=False) if args.json else text)
    try:
        if args.cmd == "search":
            hits = search(args.words, args.limit)
            out(hits, "\n".join(f"{'*' if h['installed'] else ' '} {h['id']}{'' if h['official'] else '  (third party)'}\n"
                                f"    {h['description'][:200]}" for h in hits) or "no matching plugin")
            return 0
        if args.cmd == "inventory":
            data = inventory(workspace.WORKSPACE, mcp=not args.no_mcp)
            out(data, render_inventory(data))
            return 0
        try:
            roster = workspace.load_roster()
        except (OSError, ValueError):
            raise KitError(f"could not read {workspace.ROSTER}: run aiset-init on the workspace, or pass --workspace") from None
        if args.cmd in ("add", "remove"):
            if args.cmd == "add" and not (args.skill or args.mcp):
                raise KitError("name at least one --skill or --mcp")
            if args.cmd == "remove" and not (args.skill or args.mcp or args.all):
                raise KitError("name a --skill or --mcp to remove, or pass --all")
            m = change(roster, args.agent, args.skill, args.mcp, getattr(args, "why", ""),
                       remove=args.cmd == "remove", everything=getattr(args, "all", False))
            write_text_atomic(workspace.ROSTER, json.dumps(roster, indent=2, ensure_ascii=False) + "\n", newline="\n")
            from .sync_names import sync
            sync(roster)
            out({"agent": m["id"], "skills": m.get("skills", {}), "mcp": m.get("mcp", {})},
                f"{m['id']}: skills {', '.join(m.get('skills', {})) or '-'} · connectors {', '.join(m.get('mcp', {})) or '-'}\n"
                "Written to roster.json and the agent file; it applies from the next session.")
            return 0
        try:
            count = len(inventory(workspace.WORKSPACE, mcp=False)["skills"])
        except KitError:
            count = None
        rows = table(roster, count)
        out({"agents": rows, "installedSkills": count}, render_table(rows, count))
        return 0
    except KitError as e:
        print(f"aiset skills: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
