"""Strict quote verification.

A quote counts as verified only when it appears in the source word for word,
after ignoring case, punctuation and spacing. The one tolerance is a spelling
variant of a word (authorisation / authorization), and only when that word has
no digits and is not a negation. A changed number, an added or dropped "not",
or a swapped word is never verified, however similar the strings look.

The older guard accepted any window with a difflib ratio of 0.85 or more,
which lets "within 30 days" pass for "within 14 days" and "is covered" pass
for "is not covered". A quote that starts just after a "no" in the source
("documented cor pulmonale" out of "No documented cor pulmonale") is also not
verified. The reason returned here says which of these happened.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

MIN_TOKENS = 2
MIN_CHARS = 6
SPELLING_RATIO = 0.8
MAX_SPELLING_FIXES = 2

NEGATIONS = frozenset(
    {
        "not", "no", "never", "without", "none", "nor", "non", "neither",
        "cannot", "deny", "denied", "denies", "exclude", "excluded", "excludes",
        "except", "unless", "t", "isn", "doesn", "don", "won", "aren", "wasn",
        "weren", "hasn", "haven", "didn", "shouldn", "wouldn", "couldn",
    }
)


@dataclass(frozen=True)
class QuoteCheck:
    ok: bool
    reason: str  # exact | spelling_variant | empty | too_short | changes_number
    #              | changes_negation | cuts_off_negation | changes_wording | not_found


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9]", " ", text.lower())).strip()


def _has_digit(tok: str) -> bool:
    return any(ch.isdigit() for ch in tok)


def _spelling_variant(a: str, b: str) -> bool:
    if _has_digit(a) or _has_digit(b) or a in NEGATIONS or b in NEGATIONS:
        return False
    if min(len(a), len(b)) < 4:
        return False
    return difflib.SequenceMatcher(None, a, b).ratio() >= SPELLING_RATIO


def check_quote(quote: str, source: str) -> QuoteCheck:
    q = normalize(quote)
    if not q:
        return QuoteCheck(False, "empty")
    qt = q.split()
    if len(qt) < MIN_TOKENS or len(q) < MIN_CHARS:
        return QuoteCheck(False, "too_short")
    h = normalize(source)
    ht = h.split()
    n = len(qt)
    starts = [i for i in range(len(ht) - n + 1) if ht[i : i + n] == qt]
    if starts:
        # "documented cor pulmonale" is in "No documented cor pulmonale", but the
        # quote says the opposite of the source. Count it only where it does not
        # start right after a negation.
        if any(i == 0 or ht[i - 1] not in NEGATIONS for i in starts):
            return QuoteCheck(True, "exact")
        return QuoteCheck(False, "cuts_off_negation")

    # Same-length windows that differ only by spelling variants.
    for i in range(0, max(0, len(ht) - n + 1)):
        window = ht[i : i + n]
        diffs = [(a, b) for a, b in zip(qt, window) if a != b]
        if (
            diffs
            and len(diffs) <= MAX_SPELLING_FIXES
            and len(diffs) <= max(1, n // 5)
            and all(_spelling_variant(a, b) for a, b in diffs)
        ):
            return QuoteCheck(True, "spelling_variant")

    return QuoteCheck(False, _diagnose(qt, ht))


def _diagnose(qt: list[str], ht: list[str]) -> str:
    """Why the closest passage did not count, for the reviewer."""
    n = len(qt)
    best_ratio, best = 0.0, None
    for size in (n - 1, n, n + 1):
        if size < 1:
            continue
        for i in range(0, max(0, len(ht) - size + 1)):
            window = ht[i : i + size]
            r = difflib.SequenceMatcher(None, qt, window).ratio()
            if r > best_ratio:
                best_ratio, best = r, window
    if best is None or best_ratio < 0.6:
        return "not_found"
    changed: list[str] = []
    for op, a1, a2, b1, b2 in difflib.SequenceMatcher(None, qt, best).get_opcodes():
        if op != "equal":
            changed += qt[a1:a2] + best[b1:b2]
    if any(_has_digit(t) for t in changed):
        return "changes_number"
    if any(t in NEGATIONS for t in changed):
        return "changes_negation"
    return "changes_wording"


def verified(quote: str, source: str) -> bool:
    return check_quote(quote, source).ok
