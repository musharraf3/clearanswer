"""Does the quote guard catch a model that edits its evidence?

    python evals/guard_eval.py

Takes every real quote in the recorded model outputs, makes one
meaning-changing edit to each (a number, a "not", a key word), and counts how
many the old fuzzy guard and the strict check would still show as verified.
No API key needed. Writes evals/guard_results.md.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clearanswer.strictquote import check_quote  # noqa: E402

from clearanswer.corpus import chunk_index, load_corpus  # noqa: E402


def load_pairs() -> list[tuple[str, str]]:
    index = chunk_index(load_corpus())
    pairs = []
    for f in sorted((ROOT / "examples" / "outputs").glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        for line in d.get("lines", []):
            for c in line.get("citations", []):
                ch = index.get(c["chunk_id"])
                if ch:
                    pairs.append((c["quote"], f"{ch.title}. {ch.text}"))
    return pairs


# ---- shared body: mutations, the old guard for comparison, scoring --------

import difflib  # noqa: E402
import re  # noqa: E402

ANTONYMS = {
    "covered": "excluded", "excluded": "covered", "required": "optional",
    "must": "may", "approved": "denied", "denied": "approved", "in": "out",
    "before": "after", "after": "before", "minimum": "maximum", "maximum": "minimum",
    "less": "more", "more": "less", "within": "after", "met": "unmet",
}
NEG_WORDS = ("not", "no", "never", "without")
ADD_AFTER = ("is", "are", "was", "were", "will", "must", "be", "has", "have", "does")


def old_guard(quote: str, source: str) -> bool:
    """The previous check: normalized substring, else a difflib window >= 0.85."""

    def n(t: str) -> str:
        return re.sub(r"[^a-z0-9 ]", " ", re.sub(r"\s+", " ", t.lower())).strip()

    q, h = n(quote), n(source)
    if not q:
        return False
    if q in h:
        return True
    hw, qw = h.split(), q.split()
    win = len(qw)
    return any(
        difflib.SequenceMatcher(None, q, " ".join(hw[i : i + win])).ratio() >= 0.85
        for i in range(0, max(1, len(hw) - win + 1))
    )


def _change_number(q: str) -> str | None:
    m = re.search(r"\d+(?:\.\d+)?", q)
    if not m:
        return None
    raw = m.group(0)
    new = str(int(float(raw)) * 2 + 1) if "." not in raw else f"{float(raw) * 2:.1f}"
    return q[: m.start()] + new + q[m.end() :]


def _drop_negation(q: str) -> str | None:
    for w in NEG_WORDS:
        m = re.search(rf"\b{w}\b ?", q, re.IGNORECASE)
        if m:
            return q[: m.start()] + q[m.end() :]
    return None


def _add_negation(q: str) -> str | None:
    for w in ADD_AFTER:
        m = re.search(rf"\b{w}\b", q, re.IGNORECASE)
        if m and not re.match(r"\s+not\b", q[m.end() :]):
            return q[: m.end()] + " not" + q[m.end() :]
    return None


def _swap_word(q: str) -> str | None:
    for a, b in ANTONYMS.items():
        m = re.search(rf"\b{a}\b", q, re.IGNORECASE)
        if m:
            return q[: m.start()] + b + q[m.end() :]
    return None


PREFIX_ANTONYMS = {
    "eligible": "ineligible", "complete": "incomplete", "covered": "uncovered",
    "able": "unable", "likely": "unlikely", "appropriate": "inappropriate",
    "necessary": "unnecessary", "adequate": "inadequate", "paid": "unpaid",
    "related": "unrelated", "known": "unknown", "accurate": "inaccurate",
    "correct": "incorrect", "valid": "invalid", "insured": "uninsured",
    "allowed": "disallowed", "approved": "disapproved", "consistent": "inconsistent",
}


def _flip_sign(q: str) -> str | None:
    m = re.search(r"(?<![\w.,-])\d+(?:\.\d+)?", q)
    if not m:
        return None
    return q[: m.start()] + "-" + q[m.start() :]


def _add_operator(q: str) -> str | None:
    m = re.search(r"(?<![\w.,<>=-])\d+(?:\.\d+)?", q)
    if not m:
        return None
    return q[: m.start()] + "<" + q[m.start() :]


def _prefix_antonym(q: str) -> str | None:
    for a, b in PREFIX_ANTONYMS.items():
        m = re.search(rf"\b{a}\b", q, re.IGNORECASE)
        if m:
            return q[: m.start()] + b + q[m.end() :]
    return None


def _cut_off_negation(q: str, s: str) -> str | None:
    """A quote taken from just after a negation in the source, dropping it."""
    m = re.search(r"\b(?:not|no|never|without)\s+((?:[A-Za-z][\w-]*\s+){3}[A-Za-z][\w-]*)", s)
    return m.group(1) if m else None


def _sign_amount(q: str) -> str | None:
    """Turn a charge into a credit: "$50" becomes "-$50"."""
    m = re.search(r"(?<![\w.,-])\$\d", q)
    if not m:
        return None
    return q[: m.start()] + "-" + q[m.start() :]


def _add_math_symbol(q: str) -> str | None:
    """Make an exact figure approximate: "60" becomes "≈ 60"."""
    m = re.search(r"(?<![\w.,<>=$-])\d+(?:\.\d+)?", q)
    if not m:
        return None
    return q[: m.start()] + "≈ " + q[m.start() :]


_CONTRASTS = {"but", "however", "although", "though", "whereas", "yet", "instead", "rather"}


def _far_negation(q: str, s: str) -> str | None:
    """A quote taken four to eight words after a negation in the same clause."""
    for m in re.finditer(
        r"\b(?:not|no|never|without)\b((?:,?\s+[A-Za-z][\w-]*){4,8}?),?\s+"
        r"((?:[A-Za-z][\w-]*\s+){3}[A-Za-z][\w-]*)",
        s,
    ):
        if "\n" in m.group(0) or set(m.group(1).lower().replace(",", " ").split()) & _CONTRASTS:
            continue
        return m.group(2)
    return None


def _join_sentences(q: str, s: str) -> str | None:
    """The end of one sentence and the start of the next, with the break dropped."""
    for m in re.finditer(
        r"((?:[A-Za-z][\w-]*\s+){2}([A-Za-z][\w-]*))[.!?]\s+((?:[A-Za-z][\w-]*\s+){2}[A-Za-z][\w-]*)",
        s,
    ):
        if len(m.group(2)) > 2:
            return f"{m.group(1)} {m.group(3)}"
    return None


def _split_range(q: str, s: str) -> str | None:
    """Drop the separator in a range, fraction, ratio or time: "10-20" becomes "10 20"."""
    pat = r"(?<![\w.,])(\$?\d+(?:[.,]\d+)?)\s?[-–/:]\s?(\$?\d+(?:[.,]\d+)?)(?![\w.,]?\d)"
    if re.search(pat, q):
        return re.sub(pat, r"\1 \2", q, count=1)
    m = re.search(r"(?:[A-Za-z][\w-]*\s+){1,3}" + pat + r"(?:\s+[A-Za-z][\w-]*){0,3}", s)
    if not m or "\n" in m.group(0):
        return None
    return re.sub(pat, r"\1 \2", m.group(0), count=1)


_far_negation.from_source = True  # type: ignore[attr-defined]
_join_sentences.from_source = True  # type: ignore[attr-defined]
_split_range.from_source = True  # type: ignore[attr-defined]


def _q(fn):
    return lambda q, s: fn(q)


MUTATIONS = {
    "changed number": _q(_change_number),
    "dropped negation": _q(_drop_negation),
    "added negation": _q(_add_negation),
    "swapped word": _q(_swap_word),
    "flipped sign": _q(_flip_sign),
    "added comparison": _q(_add_operator),
    "un-/in- antonym": _q(_prefix_antonym),
    "cut off a negation": _cut_off_negation,
    "signed amount": _q(_sign_amount),
    "added math symbol": _q(_add_math_symbol),
    "negation further back": _far_negation,
    "joined two sentences": _join_sentences,
    "dropped range or fraction separator": _split_range,
}


def run(pairs: list[tuple[str, str]], title: str) -> str:
    real = [(q, s) for q, s in pairs if old_guard(q, s)]
    lines = [
        f"# Quote guard: old fuzzy match vs. strict check ({title})",
        "",
        f"Real quotes from the recorded model outputs in examples/outputs: {len(pairs)}.",
        "",
        "| Quotes | Old guard accepts | Strict check accepts |",
        "|---|---|---|",
        f"| Real, as the model wrote them | {sum(old_guard(q, s) for q, s in pairs)}"
        f" | {sum(check_quote(q, s).ok for q, s in pairs)} |",
    ]
    reasons: dict[str, int] = {}
    for name, fn in MUTATIONS.items():
        tampered = [(m, s) for q, s in real if (m := fn(q, s)) and m != q]
        if not getattr(fn, "from_source", False):
            tampered = [(m, s) for m, s in tampered if f" {m.lower()} " not in f" {s.lower()} "]
        if not tampered:
            continue
        old_ok = sum(old_guard(m, s) for m, s in tampered)
        checks = [check_quote(m, s) for m, s in tampered]
        for c in checks:
            if not c.ok:
                reasons[c.reason] = reasons.get(c.reason, 0) + 1
        lines.append(
            f"| Tampered: {name} ({len(tampered)}) | {old_ok} | {sum(c.ok for c in checks)} |"
        )
    lines += [
        "",
        "Each tampered quote is a real quote with one edit that changes its meaning,",
        "or a passage lifted from the source in a way that changes it: from after a",
        "negation, across a sentence break with the break dropped, or around a",
        "range, fraction or date with its separator dropped.",
        "A tampered quote the guard accepts would be shown to a reader as verified.",
        "",
        "Reasons the strict check gave: "
        + ", ".join(f"{k} {v}" for k, v in sorted(reasons.items(), key=lambda kv: -kv[1])),
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    md = run(load_pairs(), "ClearAnswer")
    (ROOT / "evals" / "guard_results.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
