"""P2 acceptance-criteria extractor: `extract_ac(body) -> AcResult`.

Code fences and HTML comments are blanked first (line numbers are kept). Then the first rule that finds anything
wins: "ac-lines" (`AC-<n>: text`), "section" (an "Acceptance criteria" / "Definition of done" ... heading or bold
line and its list or paragraphs), "tasklist" (`- [ ]` / `- [x]` items anywhere), else "none".
"""
from __future__ import annotations

import re
from typing import List, Optional, Tuple

from .datatypes import AcItem, AcResult

_TICKS = re.compile(r"`+")
_FENCE = re.compile(r"^\s*(`{3,}|~{3,})(.*)$")
_AC_LINE = re.compile(r"^\s*(?:(?:[-*+]|\d+[.)])\s+)?(?:\*\*(AC-\d+)(?:\*\*:|:\*\*)|(AC-\d+):)\s*(.*)$")
_HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.*)$")
_BOLD_ONLY = re.compile(r"^\s*(?:\*\*([^*]+)\*\*|__([^_]+)__)\s*(?::\s*)?$")
_LIST = re.compile(r"^(\s*)(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\](?:\s+|$))?(.*)$")
_TASK = re.compile(r"^\s*[-*+]\s+\[[ xX]\](?:\s+(.*))?$")
_TITLES = {"acceptance criteria", "acceptance", "definition of done", "done when"}

Found = List[Tuple[Optional[str], str, int]]  # (author id or None, raw text, 1-based line)


def _code_spans(line: str) -> List[Tuple[int, int]]:
    """(start, end) of inline code spans: a backtick run closed by the next run of equal length (linear time)."""
    runs = [(m.start(), m.end()) for m in _TICKS.finditer(line)]
    nxt: dict = {}
    partner = [-1] * len(runs)
    for i in range(len(runs) - 1, -1, -1):
        size = runs[i][1] - runs[i][0]
        partner[i] = nxt.get(size, -1)
        nxt[size] = i
    spans, i = [], 0
    while i < len(runs):
        j = partner[i]
        if j < 0:
            i += 1
            continue
        spans.append((runs[i][0], runs[j][1]))
        i = j + 1
    return spans


def _strip_comments(line: str, in_comment: bool) -> Tuple[str, bool]:
    """Remove `<!-- ... -->` spans from one line; returns (visible text, still inside a comment).

    A `<!--` inside an inline code span on the same line does not open a comment.
    """
    spans = _code_spans(line) if "`" in line and "<!--" in line else []
    out, pos, k = "", 0, 0
    while pos < len(line):
        if in_comment:
            end = line.find("-->", pos)
            if end < 0:
                return out, True
            pos, in_comment = end + 3, False
            continue
        start = line.find("<!--", pos)
        while start >= 0:
            while k < len(spans) and spans[k][1] <= start:
                k += 1
            if k < len(spans) and pos <= spans[k][0] <= start < spans[k][1]:
                start = line.find("<!--", spans[k][1])
            else:
                break
        if start < 0:
            return out + line[pos:], False
        out, pos, in_comment = out + line[pos:start], start + 4, True
    return out, in_comment


def _is_fence_close(line: str, char: str, size: int) -> bool:
    s = line.strip()
    return len(s) >= size and set(s) == {char}


def _visible_lines(body: str) -> List[str]:
    """Body lines with fenced code and HTML comments blanked out (line numbers unchanged)."""
    lines, fence, in_comment = [], None, False
    for raw in (body or "").split("\n"):
        if fence:
            if _is_fence_close(raw, *fence):
                fence = None
            lines.append("")
            continue
        line, in_comment = _strip_comments(raw, in_comment)
        m = _FENCE.match(line)
        if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
            fence = (m.group(1)[0], len(m.group(1)))
            line = ""
        lines.append(line)
    return lines


def _finish(found: Found, rule: str, max_items: int, max_len: int) -> AcResult:
    """Collapse whitespace, cut long items, drop empty ones, number, and apply max_items."""
    clean: Found = []
    for ac_id, text, n in found:
        text = " ".join(text.split())
        if len(text) > max_len:
            text = text[:max(max_len, 1) - 1] + "…"
        if text:
            clean.append((ac_id, text, n))
    if rule == "ac-lines":  # a repeated id keeps the first
        seen, unique = set(), []
        for entry in clean:
            if entry[0] not in seen:
                seen.add(entry[0])
                unique.append(entry)
        clean = unique
    if not clean:
        return AcResult((), "none", 0)
    items = tuple(AcItem(ac_id or f"AC-{i}", text, n) for i, (ac_id, text, n) in enumerate(clean[:max_items], 1))
    return AcResult(items, rule, max(0, len(clean) - max_items))


def _rule_ac_lines(lines: List[str]) -> Found:
    found: Found = []
    for n, line in enumerate(lines, 1):
        m = _AC_LINE.match(line)
        if m:
            found.append((m.group(1) or m.group(2), m.group(3), n))
    return found


def _rule_tasklist(lines: List[str]) -> Found:
    found: Found = []
    for n, line in enumerate(lines, 1):
        m = _TASK.match(line)
        if m:
            found.append((None, m.group(1) or "", n))
    return found


def _unclose(title: str) -> str:
    """Drop an optional closing `#` run (preceded by whitespace) and trailing whitespace, in linear time."""
    t = title.rstrip()
    core = t.rstrip("#")
    return core.rstrip() if core != t and core[-1:].isspace() else t


def _section_start(line: str) -> Optional[int]:
    """Level 1-6 for a matching heading, 0 for a matching bold-only line, None otherwise."""
    m = _HEADING.match(line)
    level, title = (len(m.group(1)), _unclose(m.group(2))) if m else (0, line)
    b = _BOLD_ONLY.match(title)
    title = (b.group(1) or b.group(2)) if b else title
    if not m and not b:
        return None
    title = " ".join(title.strip().rstrip(":").split()).lower().rstrip(":").strip()
    return level if title in _TITLES else None


def _section_end(lines: List[str], start: int, level: int) -> int:
    """Index of the line that ends the section opened at `start` (len(lines) if none)."""
    for i in range(start + 1, len(lines)):
        h = _HEADING.match(lines[i])
        if _BOLD_ONLY.match(lines[i]) or (h and (level == 0 or len(h.group(1)) <= level)):
            return i
    return len(lines)


def _list_items(lines: List[str], first: int) -> Found:
    """Top-level list items of a section; nested items and continuation lines join their parent."""
    items: List[List] = []  # [line, [parts]]
    base: Optional[int] = None
    last_indent = -1
    for n, line in enumerate(lines, first):
        m = _LIST.match(line)
        if m:
            indent = len(m.group(1).expandtabs(4))
            base = indent if base is None else base
            last_indent = indent
            if indent <= base:
                items.append([n, [m.group(2)]])
            elif items:
                items[-1][1].append(m.group(2))
        elif items and line.strip() and not _HEADING.match(line) and len(line) - len(line.lstrip()) > last_indent \
                and lines[n - first - 1].strip():
            items[-1][1][-1] += " " + line.strip()
    return [(None, "; ".join(p for p in (" ".join(x.split()) for x in parts) if p), n) for n, parts in items]


def _paragraphs(lines: List[str], first: int) -> Found:
    found: Found = []
    para: List[str] = []
    start = 0
    for n, line in enumerate(lines + [""], first):
        if line.strip() and not _HEADING.match(line):
            start = start if para else n
            para.append(line.strip())
        elif para:
            found.append((None, " ".join(para), start))
            para = []
    return found


def _rule_section(lines: List[str], max_items: int, max_len: int) -> AcResult:
    for i, line in enumerate(lines):
        level = _section_start(line)
        if level is None:
            continue
        body = lines[i + 1:_section_end(lines, i, level)]
        has_list = any(_LIST.match(x) for x in body)
        found = _list_items(body, i + 2) if has_list else _paragraphs(body, i + 2)
        result = _finish(found, "section", max_items, max_len)
        if result.items:
            return result
    return AcResult((), "none", 0)


def extract_ac(body: str, *, max_items: int = 20, max_len: int = 300) -> AcResult:
    max_items = max(0, max_items)
    lines = _visible_lines(body)
    result = _finish(_rule_ac_lines(lines), "ac-lines", max_items, max_len)
    if not result.items:
        result = _rule_section(lines, max_items, max_len)
    if not result.items:
        result = _finish(_rule_tasklist(lines), "tasklist", max_items, max_len)
    return result
