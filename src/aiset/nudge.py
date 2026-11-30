#!/usr/bin/env python3
"""PreToolUse hook: keep agents' context small, and point them at teammap when the code index can answer.

  python nudge.py <workspace>     reads the hook's JSON on stdin (Claude Code passes it)

init_team.py writes it into every agent file of the team (PM, engineers, tester, integration checker), so it
runs only while one of those agents is working. Every tool call re-sends an agent's whole context, so what an
agent reads stays on the bill for the rest of its run. The hook does three things:

- blocks a whole-file read (Read without offset/limit, or a lone `cat`) of a file over the roster's
  "readCap" bytes (default 32000), and any whole read of Claude Code's own session files
  (~/.claude/projects/**.jsonl). The reason it gives names the cheaper way (teammap outline, offset/limit,
  the handoff file);
- adds a note when the agent's context passes the roster's "contextBudget" tokens (default 150000) and again
  at twice that, telling it to write its handoff and finish;
- for a grep after a symbol or a route, or a whole-file read of a long source file, adds one line with the
  teammap command that answers it, once per session.

"readCap": 0 and "contextBudget": 0 in roster.json turn those parts off; "nudge": false leaves the hook out.
"""
import json
import os
import re
import sys
import tempfile
from glob import glob

HERE = os.path.dirname(os.path.realpath(__file__))
if __name__ == "__main__" and not __package__:  # run as a file: python src/aiset/nudge.py
    sys.path.insert(0, os.path.dirname(HERE))
    __package__ = "aiset"
from .core import CONTEXT_BUDGET, _shell_segments  # noqa: E402
from .workspace import PROJECTS, norm, relative, script_command  # noqa: E402

SOURCE_EXT = (".py", ".pyi", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")
# what teammap can index: a repo with one of these at its top
INDEXABLE = ("pyproject.toml", "setup.py", "setup.cfg", "requirements.txt", "package.json", "tsconfig.json")
GREP_CMDS = {"grep", "egrep", "rg", "ag"}
LONG_FILE = 300  # lines; a whole-file read of a longer source file gets a suggestion
DEFINITION = re.compile(r"^\^?\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?"
                        r"(?:def|class|function|interface|type|const|let|var)\s+([A-Za-z_]\w*)\b")
CALL = re.compile(r"^([A-Za-z_][\w.]*)\\?\(\)?$")
IDENT = re.compile(r"^(?:\\b)?([A-Za-z_]\w{2,})(?:\\b)?$")
ROUTE = re.compile(r"^\^?['\"]?((?:/[\w{}:.-]+)+/?)['\"]?\$?$")
READ_CAP = 32_000  # bytes (about 8k tokens); a whole read of a bigger file is blocked
BINARY_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico", ".pdf", ".ipynb")
TAIL = 512 * 1024  # bytes of a transcript read to find its latest usage


def _repo(ws, path):
    """(repo name, path inside it) when path is in one of the workspace's indexable repos, else None.

    The workspace folder itself counts (repo "") once teammap has indexed something in it.
    """
    index = os.path.join(ws, ".claude", "team", "graph", "index")
    if norm(path).rstrip("/") == norm(ws).rstrip("/"):
        return ("", "") if os.path.isdir(index) and any(f.endswith(".json") for f in os.listdir(index)) else None
    rel = relative(path, ws)
    if rel is None or rel.startswith("."):
        return None
    name, _, rest = rel.partition("/")
    indexed = os.path.isfile(os.path.join(index, name + ".json"))
    if not indexed and not any(os.path.isfile(os.path.join(ws, name, f)) for f in INDEXABLE):
        return None
    return name, rest


def _grep_query(pattern):
    """[(teammap subcommand, query)] for a grep pattern the index answers, else [].

    An alternation (`update_bean|UpdateBean`, or grep's `a\\|b`) counts when every part is a name or a
    decorator, the way agents look for a function and its model in one go.
    """
    parts = [x for x in re.split(r"\\?\|", pattern.strip()) if x]
    found = [_term_query(x) for x in parts]
    if not all(q or re.fullmatch(r"@?[\w.]+", x) for x, q in zip(parts, found)):
        return []
    return [q for q in found if q]


def _term_query(pattern):
    """(teammap subcommand, query) for one search term the index answers, else None."""
    p = pattern.strip().replace("\\/", "/")
    m = ROUTE.match(p)
    if m and len(m.group(1)) > 2:
        return "endpoint", m.group(1)
    m = DEFINITION.match(p)
    if m:
        return "code", m.group(1)
    m = CALL.match(p) or IDENT.match(p)
    if m:
        name = m.group(1)
        # a plain lowercase word is as likely to be text as a name: leave it to grep
        if "_" in name or "." in name or name[0].isupper() or re.search(r"[a-z][A-Z]", name):
            return "symbol", name
    return None


def _grep_args(tokens):
    """(pattern, paths) from a grep/rg command's arguments."""
    pattern, paths, skip = None, [], False
    for i, a in enumerate(tokens):
        if skip:
            skip = False
            continue
        if a in ("-e", "--regexp") and i + 1 < len(tokens):
            pattern, skip = tokens[i + 1], True
        elif a in ("-f", "-g", "--glob", "-t", "--type", "--include", "--exclude", "-A", "-B", "-C", "-m", "--max-count"):
            skip = True
        elif a.startswith("-"):
            continue
        elif pattern is None:
            pattern = a
        else:
            paths.append(a)
    return pattern, paths


def _lines(path):
    try:
        with open(path, "rb") as f:
            return sum(1 for _ in f)
    except OSError:
        return 0


def suggest(ws, tool, inp, cwd, teammap="teammap"):
    """(key, message) for a tool call worth a suggestion, or None to stay silent."""
    def where(p, base=None):
        p = os.path.expanduser(p or "")
        return norm(os.path.normpath(p if os.path.isabs(p) else os.path.join(base or cwd or ws, p)))

    def for_grep(pattern, paths, filters="", base=None):
        if not pattern or re.search(r"\.(md|json|ya?ml|toml|txt|lock|csv|html|css)\b", filters):
            return None
        qs = _grep_query(pattern)[:3]
        if not qs or not all(_repo(ws, where(p, base)) for p in (paths or ["."])):
            return None
        sub, name = qs[0]
        what = {"endpoint": "the handler, its request/response models and the frontend callers",
                "code": "just that definition with line numbers",
                "symbol": "its definition, signature, callers and callees"}[sub]
        more = "".join(f", then `{s} {n}`" for s, n in qs[1:])
        return " ".join(f"{s}:{n}" for s, n in qs), (
            f"aiset: `{teammap} {sub} {name}` gives {what} in one call{more}. "
            "Use teammap first for names and routes; grep for text it doesn't index.")

    def for_read(path):
        if not path.endswith(SOURCE_EXT):
            return None
        hit = _repo(ws, path)
        n = _lines(path) if hit else 0
        if n <= LONG_FILE:
            return None
        rel = "/".join(p for p in hit if p)
        return f"read:{rel}", (f"aiset: {rel} has {n} lines. `{teammap} outline {os.path.basename(path)}` shows its "
                               "parts and their sizes; `code <name>` prints one definition. "
                               "Read with offset/limit for the part you'll edit.")

    if tool == "Grep":
        return for_grep(inp.get("pattern", ""), [inp["path"]] if inp.get("path") else [],
                        f"{inp.get('glob', '')} {inp.get('type', '')}")
    if tool == "Read":
        if inp.get("offset") or inp.get("limit"):
            return None
        return for_read(where(inp.get("file_path")))
    if tool == "Bash":
        cmd = inp.get("command", "")
        if "teammap" in cmd:
            return None
        run = re.search(r"(?:^|&&\s*|;\s*)(?P<runner>(?:python(?:\d+(?:\.\d+)*)?\s+-m\s+pytest|uv\s+run\s+pytest|pytest|npm\s+test|npx\s+(?:jest|vitest)|jest|vitest|go\s+test|make\s+test)(?:\s+[^|;]*)?)\s*\|\s*(?:tail|head)\b", cmd)
        if run:
            command = re.sub(r"\s+2>&1\s*$", "", run.group("runner").strip())
            return f"run:{command}", (f"aiset: use `{teammap} run -- {command}` instead of piping test output to tail/head. "
                                      "It saves the full log and prints parsed counts and grouped failures, or the last 30 lines.")
        segments, here = list(_shell_segments(cmd)), None
        for tok in segments:
            verb, args = os.path.basename(tok[0]), tok[1:]
            if verb == "cd" and args:
                here = where(args[0], here)
                continue
            if verb == "git" and args[:1] == ["grep"]:
                verb, args = "grep", args[1:]
            if verb in GREP_CMDS:
                pattern, paths = _grep_args(args)
                return for_grep(pattern, paths, " ".join(a for a in args if "." in a and a not in paths), here)
            # a cat on its own (after an optional cd); piped into head or grep it's a partial read
            if verb == "cat" and len(args) == 1 and len(segments) - (here is not None) == 1:
                return for_read(where(args[0], here))
    return None


def config(ws):
    """(read cap in bytes, context budget in tokens) from the workspace's roster.json; 0 turns a part off."""
    try:
        with open(os.path.join(ws, ".claude", "team", "roster.json"), encoding="utf-8-sig") as f:
            roster = json.load(f)
    except (OSError, ValueError, TypeError):
        roster = {}
    out = []
    for key, default in (("readCap", READ_CAP), ("contextBudget", CONTEXT_BUDGET)):
        v = roster.get(key, default) if isinstance(roster, dict) else default
        out.append(v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else default)
    return tuple(out)


def _is_transcript(path):
    p = norm(path).lower()
    return p.endswith(".jsonl") and p.startswith(norm(PROJECTS).lower().rstrip("/") + "/")


def _size(path):
    try:
        return os.path.getsize(path)
    except OSError:
        return 0


def guard(ws, tool, inp, cwd, teammap="teammap", cap=READ_CAP):
    """The reason to block a tool call that would pull a whole big file into the context, or None."""
    def where(p, base=None):
        # norm() turns Git Bash's /c/Users/... into c:/Users/..., a path Windows Python can open
        p = norm(os.path.expanduser(p or ""))
        return os.path.normpath(p if os.path.isabs(p) else os.path.join(norm(base or cwd or ws), p))

    def check(path):
        if _is_transcript(path):
            return ("aiset: this is a Claude Code session transcript; it's huge and would stay in your context for "
                    "every later turn. Read the agent's report instead: its final message, or "
                    "`handoff/<agent-id>.md` on the task board.")
        if not cap or path.lower().endswith(BINARY_EXT):
            return None
        size = _size(path)
        if size <= cap:
            return None
        if path.endswith(".md") and os.path.isfile(path[:-3] + ".index.md"):
            hint = f"Read `{os.path.basename(path)[:-3]}.index.md` first, then the sections you need. "
        elif path.endswith(SOURCE_EXT):
            hint = (f"`{teammap} outline {os.path.basename(path)}` shows its parts with line ranges and "
                    f"`{teammap} code <name>` prints one definition. ")
        else:
            hint = ""
        return (f"aiset: {os.path.basename(path)} is {size // 1000} KB (about {size // 4000}k tokens), and a whole "
                f"read stays in your context for every later turn. {hint}"
                "Read it with offset/limit for the part you need (several ranges in one call if you need more).")

    if tool == "Read":
        if inp.get("offset") or inp.get("limit"):
            return None
        return check(where(inp.get("file_path")))
    if tool == "Bash":
        segments, here = list(_shell_segments(inp.get("command", ""))), None
        for tok in segments:
            verb, args = os.path.basename(tok[0]), tok[1:]
            if verb == "cd" and args:
                here = where(args[0], here)
                continue
            if verb == "cat" and len(args) == 1 and len(segments) - (here is not None) == 1:
                return check(where(args[0], here))
    return None


def _tail(path, n=TAIL):
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.path.getsize(path) - n))
            return f.read()
    except OSError:
        return b""


def context_size(path):
    """Tokens of context in the latest real assistant turn of a transcript (0 when there is none yet)."""
    for line in reversed(_tail(path).splitlines()):
        if b'"usage"' not in line or b'"assistant"' not in line:
            continue
        try:
            msg = json.loads(line).get("message") or {}
        except ValueError:
            continue
        u = msg.get("usage")
        if not u or msg.get("model") == "<synthetic>":
            continue
        return sum(u.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
    return 0


def transcript_of(data):
    """The transcript of the agent making this call: a subagent's own file when the hook input says which
    (agent_id, or the file holding this tool_use_id), else the session's. None when it can't be told apart."""
    main = data.get("transcript_path")
    if not main:
        return None
    base = main[:-6] if main.endswith(".jsonl") else main
    agent = re.sub(r"[^\w-]", "", str(data.get("agent_id") or ""))
    if agent:
        own = os.path.join(base, "subagents", f"agent-{agent}.jsonl")
        if os.path.isfile(own):
            return own
    subs = glob(os.path.join(base, "subagents", "*.jsonl"))
    if not subs:
        return main
    call = str(data.get("tool_use_id") or "").encode()
    if not call:
        return None  # subagents are running and nothing says whose call this is
    subs.sort(key=lambda p: -_mtime(p))
    for path in [main] + subs[:8]:
        if call in _tail(path, 64 * 1024):
            return path
    return None


def _mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return 0


def budget_note(data, budget):
    """(key, note) when the calling agent's context has passed the budget (or twice it), else None."""
    if not budget:
        return None
    path = transcript_of(data)
    ctx = context_size(path) if path else 0
    if ctx < budget:
        return None
    level = 2 if ctx >= 2 * budget else 1
    return f"ctx{level}:{os.path.basename(path)}", (
        f"aiset: your context is about {ctx // 1000}k tokens, and every tool call re-sends all of it. "
        + ("Stop exploring now. " if level == 2 else "Wrap up. ")
        + "Engineers and checkers: write your handoff with what's done, what's left and where, then finish; the PM "
        "can send a fresh agent for the rest. PM: bring the board up to date (log.md, open items in brief.md) and "
        "suggest the user continue in a fresh session (/clear); the board keeps the state.")


def _seen(session, key):
    """True when this session already got this suggestion; records it otherwise."""
    name = re.sub(r"[^\w-]", "", session or "none")
    path = os.path.join(tempfile.gettempdir(), f"aiset-nudge-{name}.txt")
    try:
        with open(path, encoding="utf-8") as f:
            if key in f.read().splitlines():
                return True
    except OSError:  # no file yet: nothing suggested in this session so far
        pass
    try:
        with open(path, "a", encoding="utf-8") as f:
            f.write(key + "\n")
    except OSError:  # can't record it: the suggestion may come again, which beats staying silent
        pass
    return False


def main(argv):
    try:
        data = json.load(sys.stdin)
        ws = os.path.abspath(argv[0]) if argv else data.get("cwd")
        cap, budget = config(ws)
        tool, inp, teammap = data.get("tool_name"), data.get("tool_input") or {}, script_command("teammap")
        reason = guard(ws, tool, inp, data.get("cwd"), teammap, cap)
        if reason:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                     "permissionDecisionReason": reason}}))
            return 0
        notes = []
        for hit in (budget_note(data, budget), suggest(ws, tool, inp, data.get("cwd"), teammap)):
            if hit and not _seen(data.get("session_id"), hit[0]):
                notes.append(hit[1])
        if notes:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": "\n".join(notes)}}))
    except Exception:  # a hint is never worth getting in the agent's way
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
