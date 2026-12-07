"""P4 claim-label parser (part of #61, #116): `parse_claims(text) -> [Claim]`, `count_claims(text) -> {"V","S","?"}`.

A label is `[V]`, `[S]` or `[?]`, optionally with evidence after one space (`[V core.py:117]`), anywhere on a line;
each label is one Claim. Not labels: inline code spans, fenced code blocks (``` or ~~~), `[V](url)` / `[V][1]` links,
checkboxes, lowercase. Evidence may contain balanced brackets (`[V see [1]]`). `text` is the line without its
labels (and the whitespace before each) and without the list marker.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Tuple

from .datatypes import Claim

_OPEN = re.compile(r"\[(V|S|\?)(?=[ \]])")
_CODE = re.compile(r"(`+)(?!`).*?(?<!`)\1(?!`)")
_MARKER = re.compile(r"^\s*(?:[-*+]|\d+[.)])(?:\s+|$)")
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")


def _close(line: str, start: int) -> int:
    """Index of the `]` that balances an open bracket whose content starts at `start`, or -1."""
    depth = 1
    for j in range(start, len(line)):
        depth += (line[j] == "[") - (line[j] == "]")
        if depth == 0:
            return j
    return -1


def _labels(line: str) -> List[Tuple[int, int, str, str]]:
    """(start, end, label, evidence) of every label on one line, skipping inline code."""
    found, i = [], 0
    while i < len(line):
        if line[i] == "`":
            m = _CODE.match(line, i)
            i = m.end() if m else i + len(re.match(r"`+", line[i:]).group())
            continue
        m = _OPEN.match(line, i)
        end = _close(line, m.end()) if m else -1
        nxt = line[end + 1:end + 2]
        if end < 0 or nxt == "(" or (nxt == "[" and not _OPEN.match(line, end + 1)):  # link / reference link
            i += 1
            continue
        found.append((i, end + 1, m.group(1), line[m.end():end].strip()))
        i = end + 1
    return found


def _strip(line: str, labels: List[Tuple[int, int, str, str]]) -> str:
    out, pos = "", 0
    for start, end, _, _ in labels:
        out += line[pos:start].rstrip()
        pos = end
    return (out + line[pos:]).strip()


def parse_claims(text: Optional[str]) -> List[Claim]:
    out, fence = [], None
    for n, raw in enumerate((text or "").split("\n"), 1):
        raw = raw.rstrip("\r")
        f = _FENCE.match(raw)
        if fence:
            if f and f.group(1)[0] == fence[0] and len(f.group(1)) >= len(fence) and not f.group(2).strip():
                fence = None
            continue
        if f and not (f.group(1)[0] == "`" and "`" in f.group(2)):
            fence = f.group(1)
            continue
        line = _MARKER.sub("", raw, 1)
        labels = _labels(line)
        if labels:
            body = _strip(line, labels)
            out.extend(Claim(label, body, ev, n) for _, _, label, ev in labels)
    return out


def count_claims(text: Optional[str]) -> Dict[str, int]:
    counts = {"V": 0, "S": 0, "?": 0}
    for c in parse_claims(text):
        counts[c.label] += 1
    return counts
