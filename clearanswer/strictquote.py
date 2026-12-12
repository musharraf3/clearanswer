"""Strict quote verification.

A quote counts as verified only when it appears in the source token for token.
Case and spacing are ignored. Punctuation is ignored too, except where it
carries meaning:

- a sign on a number ("-5 mg" is not "5 mg"),
- a decimal point ("1.5" is not "15"),
- a comparison operator ("<140" is not ">140", "<=" is not "<"),
- a percent sign.

Thousands separators are dropped ("1,000" matches "1000").

The one tolerance is a spelling variant, and only from explicit lists of
equivalent forms: British and American spellings such as authorisation /
authorization, centre / center, haemoglobin / hemoglobin, cancelled /
canceled. There is no similarity threshold, so "eligible" never passes for
"ineligible", "hypertension" never passes for "hypotension", and "filed" never
passes for "filled".

A quote that appears in the source but sits inside a negated clause is not
verified: "chest pain at rest" out of "No evidence of chest pain at rest" says
the opposite of the source. A negation within the three tokens before the
quote, in the same sentence, blocks it.

The reason returned says which of these happened, for the reviewer.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

MIN_TOKENS = 2
MIN_CHARS = 6
NEGATION_LOOKBACK = 3

NEGATIONS = frozenset(
    {
        "not", "no", "never", "without", "none", "nor", "non", "neither",
        "cannot", "deny", "denied", "denies", "exclude", "excluded", "excludes",
        "except", "unless", "absent", "t", "isn", "doesn", "don", "won", "aren",
        "wasn", "weren", "hasn", "haven", "didn", "shouldn", "wouldn", "couldn",
    }
)

# Regular British-to-American endings. Two words are equivalent only if both
# end up identical after these rewrites.
_SPELLING_RULES: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(p), r)
    for p, r in (
        (r"isation(s?)$", r"ization\1"),
        (r"ise(d|s|r|rs)?$", r"ize\1"),
        (r"ising$", "izing"),
        (r"yse(d|s)?$", r"yze\1"),
        (r"ysing$", "yzing"),
        (r"our(s|ed|ing|able|ite|ites)?$", r"or\1"),
        (r"(?<=[^aeiou])tre(s)?$", r"ter\1"),
        (r"(?<=[^aeiou])bre(s)?$", r"ber\1"),
        (r"ogue(s)?$", r"og\1"),
        (r"(?<=[a-z])ae(?=[a-z])", "e"),
        (r"^oe(?=[a-z])", "e"),
        (r"(?<=[a-z])oe(?=[a-z])", "e"),
        (r"gement(s?)$", r"gment\1"),
        (r"ence$", "ense"),
    )
)

# Irregular pairs, listed word by word so that a rule never merges two real
# words (a general "-lled" rule would make "filled" match "filed").
_SPELLING_PAIRS = {
    "cancelled": "canceled", "cancelling": "canceling",
    "labelled": "labeled", "labelling": "labeling",
    "modelled": "modeled", "modelling": "modeling",
    "travelled": "traveled", "travelling": "traveling",
    "counselled": "counseled", "counselling": "counseling",
    "signalled": "signaled", "signalling": "signaling",
    "totalled": "totaled", "totalling": "totaling",
    "fuelled": "fueled", "levelled": "leveled",
    "enrolment": "enrollment", "enrolments": "enrollments",
    "fulfil": "fulfill", "fulfilment": "fulfillment",
    "ageing": "aging", "programme": "program", "programmes": "programs",
    "grey": "gray", "mould": "mold", "manoeuvre": "maneuver",
    "practise": "practice", "practised": "practiced",
}

# Words the endings above would wrongly turn into another real word.
_NO_SPELLING_RULES = frozenset(
    {"four", "your", "our", "hour", "pour", "tour", "prise", "does", "shoe",
     "shoes", "toe", "toes"}
)

_TOKEN = re.compile(
    r"""
    (?P<op><=|>=|=<|=>|\+/-|<|>|=)
    | (?P<num>[0-9][0-9,]*(?:\.[0-9]+)?%?)
    | (?P<word>[a-z]+)
    | (?P<stop>[.;:!?](?=\s|$))
    """,
    re.VERBOSE,
)

_UNICODE = {
    "≤": "<=", "≥": ">=", "±": "+/-", "−": "-",
    "–": "-", "—": " ", "‘": "'", "’": "'",
}


@dataclass(frozen=True)
class QuoteCheck:
    ok: bool
    reason: str  # exact | spelling_variant | empty | too_short | changes_number
    #              | changes_operator | changes_negation | cuts_off_negation
    #              | changes_wording | not_found


def _prep(text: str) -> str:
    text = text.lower()
    for k, v in _UNICODE.items():
        text = text.replace(k, v)
    return text


def tokenize(text: str) -> tuple[list[str], list[int]]:
    """Tokens, and for each token the number of the sentence it is in."""
    text = _prep(text)
    toks: list[str] = []
    sents: list[int] = []
    sentence = 0
    for m in _TOKEN.finditer(text):
        kind = m.lastgroup
        if kind == "stop":
            sentence += 1
            continue
        tok = m.group(kind)
        if kind == "num":
            tok = re.sub(r"(?<=[0-9]),(?=[0-9])", "", tok).rstrip(",")
            # A minus or plus sign belongs to the number when it stands alone in
            # front of it ("-5", "(-5", "by +2"), not when it joins two things
            # ("10-20", "covid-19") or ends a "+/-".
            start = m.start()
            if start > 0 and text[start - 1] in "-+" and text[max(0, start - 3) : start] != "+/-":
                before = text[start - 2] if start >= 2 else " "
                if not (before.isalnum() or before in ")]"):
                    tok = text[start - 1] + tok
        toks.append(tok)
        sents.append(sentence)
    return toks, sents


def normalize(text: str) -> str:
    return " ".join(tokenize(text)[0])


def _is_number(tok: str) -> bool:
    return any(ch.isdigit() for ch in tok)


def _is_operator(tok: str) -> bool:
    return not tok[0].isalnum() and not _is_number(tok)


def canonical_spelling(word: str) -> str:
    if word in _SPELLING_PAIRS:
        return _SPELLING_PAIRS[word]
    if word in _NO_SPELLING_RULES or not word.isalpha() or len(word) < 4:
        return word
    out = word
    for pattern, repl in _SPELLING_RULES:
        out = pattern.sub(repl, out)
    return out


def spelling_equivalent(a: str, b: str) -> bool:
    if a == b:
        return True
    if a in NEGATIONS or b in NEGATIONS:
        return False
    return canonical_spelling(a) == canonical_spelling(b)


def _negated(start: int, ht: list[str], hs: list[int]) -> bool:
    for j in range(max(0, start - NEGATION_LOOKBACK), start):
        if hs[j] == hs[start] and ht[j] in NEGATIONS:
            return True
    return False


def check_quote(quote: str, source: str) -> QuoteCheck:
    qt, _ = tokenize(quote)
    if not qt:
        return QuoteCheck(False, "empty")
    if len(qt) < MIN_TOKENS or len(" ".join(qt)) < MIN_CHARS:
        return QuoteCheck(False, "too_short")
    ht, hs = tokenize(source)
    n = len(qt)
    windows = range(0, max(0, len(ht) - n + 1))

    exact = [i for i in windows if ht[i : i + n] == qt]
    if exact:
        if any(not _negated(i, ht, hs) for i in exact):
            return QuoteCheck(True, "exact")
        return QuoteCheck(False, "cuts_off_negation")

    variant_negated = False
    for i in windows:
        window = ht[i : i + n]
        diffs = [(a, b) for a, b in zip(qt, window, strict=True) if a != b]
        if diffs and all(spelling_equivalent(a, b) for a, b in diffs):
            if not _negated(i, ht, hs):
                return QuoteCheck(True, "spelling_variant")
            variant_negated = True
    if variant_negated:
        return QuoteCheck(False, "cuts_off_negation")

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
    if any(_is_operator(t) for t in changed):
        return "changes_operator"
    if any(_is_number(t) for t in changed):
        return "changes_number"
    if any(t in NEGATIONS for t in changed):
        return "changes_negation"
    return "changes_wording"


def verified(quote: str, source: str) -> bool:
    return check_quote(quote, source).ok
