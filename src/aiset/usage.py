"""aiset usage: where the team's tokens went, by agent and model, with the runs that cost the most.

  aiset usage                    the workspace you're in (else the team aiset-init set up most recently), last 7 days
  aiset usage --days 30          a longer window
  aiset usage --top 20           more of the most expensive runs and tasks
  aiset usage --json             machine-readable
  aiset usage --workspace TEAM   another team, by folder or team name

It reads the transcripts Claude Code already writes (the same ones the office reads) and changes nothing.
Costs are estimates at list prices (core.PRICES). Every tool call re-sends an agent's whole context, so the
cost of a run is roughly its turns times its context: the report shows both, and points out the usual causes
(runs past the context budget, expensive models on reading and checking, long lead sessions, agents with no
pinned model).
"""
import argparse
import json
import os
import sys
import time
from collections import Counter

if __name__ == "__main__" and not __package__:  # run as a file: python src/aiset/usage.py
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
    __package__ = "aiset"

# roles whose work is reading and checking: Haiku does it for a fraction of the price
READING_ROLES = {"tester", "integration-checker", "Explore", "general-purpose", "claude-code-guide"}
LONG_LEAD = 200  # turns; a lead session longer than this pays for its whole history on every turn


def _agent(t):
    return t.agent_type or ("lead" if t.kind == "main" else "?")


def summarize(transcripts, roster, budget, top=10, tasks=None):
    """The report as a dict, from parsed core.Transcript objects (already refreshed)."""
    names = {m["id"]: m["name"] for m in (roster or {}).get("members", [])}
    label = lambda a: f"{a} ({names[a]})" if a in names else a
    runs = [t for t in transcripts if t.totals["turns"]]
    mix = Counter()
    by = {}
    for t in runs:
        for k in ("input", "cacheWrite", "cacheRead", "output", "turns"):
            mix[k] += t.totals[k]
        mix["cost"] += t.totals["cost"]
        seen = set()
        for fam, i, cw, cr, out, cost in t.usage.values():
            row = by.setdefault((_agent(t), fam), Counter())
            row["cost"] += cost
            row["turns"] += 1
            row["tokens"] += i + cw + cr + out
            row["cacheRead"] += cr
            if fam not in seen:
                row["runs"] += 1
                seen.add(fam)
    total = mix["cost"] or 1
    agents = sorted(({"agent": label(a), "model": fam, "runs": r["runs"], "turns": r["turns"], "tokens": r["tokens"],
                      "cacheRead": r["cacheRead"], "cost": round(r["cost"], 2), "share": round(100 * r["cost"] / total, 1)}
                     for (a, fam), r in by.items()), key=lambda x: -x["cost"])
    runs.sort(key=lambda t: -t.totals["cost"])
    top_runs = [{"agent": label(_agent(t)), "kind": t.kind, "project": t.project, "title": t.title or "(untitled)",
                 "turns": t.totals["turns"], "peakContext": t.peak, "cost": round(t.totals["cost"], 2),
                 "models": sorted({row[0] for row in t.usage.values()}), "path": t.path} for t in runs[:top]]

    findings = []
    if budget:
        over = [t for t in runs if t.peak >= budget]
        if over:
            cost = sum(t.totals["cost"] for t in over)
            findings.append(f"{len(over)} of {len(runs)} runs went past the context budget ({budget // 1000}k tokens per "
                            f"turn): ${cost:.2f}, {100 * cost / total:.0f}% of the cost. Every turn re-sends the whole "
                            "context: split long work, and start a fresh session or agent for the next step.")
    reading = [(a, r) for (a, fam), r in by.items() if fam in ("opus", "fable") and a in READING_ROLES]
    if reading:
        cost = sum(r["cost"] for _, r in reading)
        findings.append(f"Reading and checking on Opus/Fable ({', '.join(sorted({label(a) for a, _ in reading}))}): "
                        f"${cost:.2f}. Haiku does this work for a fraction of the price: pin it in Settings, or have the "
                        "PM pass model: haiku.")
    leads = [t for t in runs if t.kind == "main" and t.totals["turns"] > LONG_LEAD]
    if leads:
        cost = sum(t.totals["cost"] for t in leads)
        findings.append(f"{len(leads)} lead session(s) ran over {LONG_LEAD} turns: ${cost:.2f}. Start each task in a "
                        "fresh session (/clear); the task board and the episode keep the state.")
    unpinned = [m["name"] for m in (roster or {}).get("members", []) if m.get("id") != "pm" and not m.get("model")]
    if unpinned:
        findings.append(f"No pinned model for {', '.join(unpinned)}: they run on whatever the PM passes, else the "
                        "session's model (often Opus). `aiset-init <folder> --default-models` or Settings pins one.")

    out = {"runs": len(runs), "turns": mix["turns"], "cost": round(mix["cost"], 2),
           "tokens": {k: mix[k] for k in ("input", "cacheWrite", "cacheRead", "output")},
           "byAgent": agents, "topRuns": top_runs, "findings": findings}
    if tasks is not None:
        rows = sorted(((tid, u) for tid, u in tasks.items() if not tid.startswith("current:")),
                      key=lambda x: -x[1]["tokens"]["cost"])
        out["topTasks"] = [{"task": tid, "cost": round(u["tokens"]["cost"], 2), "turns": u["tokens"]["turns"],
                            "agents": [label(a["agent"]) for a in u["agents"]]} for tid, u in rows[:top]]
    return out


def _tok(n):
    return f"{n / 1e6:.1f}M" if n >= 1e6 else f"{n / 1e3:.0f}k" if n >= 1e3 else str(n)


def render(r, days, team):
    lines = [f"aiset usage · {team} · last {days:g} days · {r['runs']} runs, {r['turns']} turns, "
             f"≈${r['cost']:.2f} at list prices"]
    t = r["tokens"]
    if r["runs"]:
        lines.append(f"  tokens: cache read {_tok(t['cacheRead'])} · cache write {_tok(t['cacheWrite'])} · "
                     f"output {_tok(t['output'])} · fresh input {_tok(t['input'])}")
        if t["cacheRead"] > 10 * (t["output"] + t["input"] + t["cacheWrite"]):
            lines.append("  Most of it is context re-read on every turn: fewer turns and smaller contexts save the most.")
    else:
        lines.append("  No agent activity in this window.")
        return "\n".join(lines)
    lines += ["", "by agent and model", f"  {'agent':34} {'model':7} {'runs':>5} {'turns':>6} {'cache rd':>9} {'cost':>9} {'share':>6}"]
    for a in r["byAgent"]:
        lines.append(f"  {a['agent'][:34]:34} {a['model']:7} {a['runs']:>5} {a['turns']:>6} {_tok(a['cacheRead']):>9} "
                     f"${a['cost']:>8.2f} {a['share']:>5.1f}%")
    lines += ["", "most expensive runs"]
    for x in r["topRuns"]:
        lines.append(f"  ${x['cost']:>7.2f}  {x['agent'][:28]:28} {'/'.join(x['models']):13} {x['turns']:>4} turns  "
                     f"peak ctx {_tok(x['peakContext']):>5}  {x['title'][:50]}")
    if r.get("topTasks"):
        lines += ["", "most expensive tasks"]
        for x in r["topTasks"]:
            lines.append(f"  ${x['cost']:>7.2f}  {x['task'][:40]:40} {x['turns']:>5} turns  {', '.join(x['agents'][:4])}")
    if r["findings"]:
        lines += ["", "what to change"]
        lines += [f"  - {f}" for f in r["findings"]]
    return "\n".join(lines)


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles default to cp1252
    ap = argparse.ArgumentParser(prog="aiset usage", description="Where the team's tokens went: by agent and model, "
                                 "the most expensive runs and tasks, and what to change.")
    ap.add_argument("--days", type=float, default=7, help="how far back to look (default 7)")
    ap.add_argument("--top", type=int, default=10, help="rows of expensive runs and tasks (default 10)")
    ap.add_argument("--json", action="store_true", help="machine-readable output")
    ap.add_argument("--workspace", help="a folder made by aiset-init, or its team name")
    args = ap.parse_args(argv)
    if args.days <= 0 or args.top <= 0:
        ap.error("--days and --top must be positive")

    # every module reads its paths from workspace.py on import, so settle the workspace first (as server.py does)
    from . import registry
    if args.workspace:
        os.environ["AISET_WORKSPACE"] = registry.resolve(args.workspace)
    elif not (os.environ.get("AISET_WORKSPACE") or os.environ.get("AGENT_OFFICE_WORKSPACE") or registry.enclosing(os.getcwd())):
        known = registry.workspaces()
        if known:
            os.environ["AISET_WORKSPACE"] = known[0]["path"]
    from . import workspace
    from .core import Office, context_budget
    try:
        roster = workspace.load_roster()
    except (OSError, ValueError):
        sys.exit(f"aiset usage: could not read {workspace.ROSTER}. Run aiset-init on the workspace first, or pass --workspace.")
    office = Office(roster, args.days * 24)
    live = office.scan()
    report = summarize(live, roster, context_budget(roster), args.top, office.tasks_usage(time.time()))
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(render(report, args.days, roster.get("team", "team")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
