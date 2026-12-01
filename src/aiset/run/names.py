"""P8 board slug and branch name from an issue number and title (interfaces.md "P8").

The title is NFKD-folded to ASCII, lowercased, and every run of other characters becomes one `-`. The slug is cut
to max_len at the last `-` that fits (`issue-<n>` is never cut), and the branch name to its own max_len.
"""
from __future__ import annotations

import re
import unicodedata


def _cut(head: str, words: str, max_len: int) -> str:
    room = max_len - len(head) - 1
    if room < 1:
        words = ""  # `issue-<n>` alone is longer than max_len: it is never cut
    elif len(words) > room:
        words = words[:room + 1]
        words = words[:words.rfind("-")] if "-" in words else ""
    words = words.strip("-")
    return f"{head}-{words}" if words else head


def _words(title: str) -> str:
    """NFKD-fold the title to ASCII (accents become combining marks and are dropped), lowercase, and turn every
    run of other characters into one `-`. Used by both board_slug and branch_name."""
    folded = unicodedata.normalize("NFKD", title or "").encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", folded.lower()).strip("-")


def board_slug(number: int, title: str, *, max_len: int = 40) -> str:
    return _cut(f"issue-{number}", _words(title), max_len)


def branch_name(number: int, title: str, *, prefix: str = "aiset/", max_len: int = 60) -> str:
    return prefix + _cut(f"issue-{number}", _words(title), max_len - len(prefix))
