"""P3 AC verdict parser (part of #58, #115): `parse_verdicts(docs, known) -> {ac id: Verdict}`.

`docs` is `(name, text)` in the order the documents were written; the caller reads the files. A verdict line,
outside fenced code blocks (``` or ~~~), case-insensitive:

    [- or * ]AC-<n>[**]: <status>[ <sep> <evidence>]
    status: pass | fail | done | untested | blocked | not mine | not-mine     (whole word)
    sep:    ·  -  –  —  :

`**AC-1**` (bold id) and `AC-1 :` (space before the colon) parse. Anything after the status that doesn't start
with a separator makes the line not a verdict (`AC-1: passed`, `AC-1: pass because ...`). `AC-01` is `AC-1`;
the id is stored as `AC-<n>`, the status in lowercase, `not mine` as `not-mine`.

A later line wins, except that `not-mine` never replaces an earlier verdict from a different doc (engineer A
`done`, engineer B `not mine` -> `done`); within one doc a later `not mine` does replace. Ids not in `known`
(normalised the same way) are ignored; ids with no verdict are left out.
"""
from __future__ import annotations

import re
from typing import Dict, Iterable, Optional, Sequence, Tuple

from .datatypes import Verdict

_LINE = re.compile(
    r"[ \t]*(?:[-*][ \t]+)?(\*\*)?AC-0*(\d+)(?(1)\*\*)[ \t]*:[ \t]*"
    r"(pass|fail|done|untested|blocked|not(?:[ \t]+|-)mine)(?![\w-])(.*)",
    re.IGNORECASE)
_SEP = re.compile(r"[ \t]*[·\-–—:](.*)")
_FENCE = re.compile(r"[ \t]*(`{3,}|~{3,})(.*)")
_ID = re.compile(r"\s*AC-0*(\d+)\s*", re.IGNORECASE)


def _norm(ac: str) -> Optional[str]:
    m = _ID.fullmatch(ac or "")
    return f"AC-{int(m.group(1))}" if m else None


def _verdict(line: str) -> Optional[Tuple[str, str, str]]:
    """(id, status, evidence) of one verdict line, or None."""
    m = _LINE.match(line)
    if not m:
        return None
    rest = m.group(4)
    if rest.strip():
        s = _SEP.match(rest)
        if not s:
            return None
        rest = s.group(1)
    status = m.group(3).lower()
    if status.startswith("not"):
        status = "not-mine"
    return f"AC-{int(m.group(2))}", status, rest.strip()


def parse_verdicts(docs: Sequence[Tuple[str, str]], known: Iterable[str]) -> Dict[str, Verdict]:
    known = {k for k in (_norm(a) for a in known) if k}
    out: Dict[str, Verdict] = {}
    for name, text in docs:
        fence = None
        for n, raw in enumerate((text or "").split("\n"), 1):
            line = raw.rstrip("\r")
            f = _FENCE.match(line)
            if fence:
                if f and f.group(1)[0] == fence[0] and len(f.group(1)) >= len(fence) and not f.group(2).strip():
                    fence = None
                continue
            if f:
                fence = f.group(1)
                continue
            v = _verdict(line)
            if not v or v[0] not in known:
                continue
            ac, status, evidence = v
            prev = out.get(ac)
            if status == "not-mine" and prev and prev.source != name:
                continue
            out[ac] = Verdict(ac, status, evidence, name, n)
    return out
