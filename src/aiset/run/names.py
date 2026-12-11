"""Board slug and branch name from an issue number and title."""
from __future__ import annotations

import re
import unicodedata


# Letters NFKD does not decompose; without this they would be dropped, not folded.
_FOLD = str.maketrans({
    "ı": "i", "ß": "ss", "ø": "o", "æ": "ae", "đ": "d",
    "Ø": "O", "Æ": "AE", "Đ": "D",
})


def _slug_words(title: str) -> str:
    normalized = unicodedata.normalize("NFKD", (title or "").translate(_FOLD))
    ascii_title = normalized.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", ascii_title.lower()).strip("-")


def _cut(head: str, words: str, max_len: int) -> str:
    room = max_len - len(head) - 1
    if room < 1:
        words = ""  # `issue-<n>` alone is longer than max_len: it is never cut
    elif len(words) > room:
        words = words[:room + 1]
        words = words[:words.rfind("-")] if "-" in words else ""
    words = words.strip("-")
    return f"{head}-{words}" if words else head


def board_slug(number: int, title: str, *, max_len: int = 40) -> str:
    return _cut(f"issue-{number}", _slug_words(title), max_len)


def branch_name(number: int, title: str, *, prefix: str = "aiset/", max_len: int = 60) -> str:
    return prefix + _cut(f"issue-{number}", _slug_words(title), max_len - len(prefix))
