"""Groundedness guard v2.

Stricter than FirstPass v1: each citation names a specific chunk_id, and the
quote must appear verbatim (ignoring case and punctuation) in THAT chunk — not
merely anywhere in the corpus. A changed number, negation or word is never
verified, however similar it looks (see strictquote.py). Pure Python, runs in every mode, flags failures for human review.
"""

from __future__ import annotations

from .corpus import Chunk
from .models import DecodeResult, GroundednessReport
from .strictquote import check_quote

REASONS = {
    "changes_number": "a number differs from the cited chunk",
    "changes_negation": "a negation differs from the cited chunk",
    "changes_wording": "the wording differs from the cited chunk",
    "cuts_off_negation": "quote drops a negation that comes just before it",
    "too_short": "quote too short to verify",
    "empty": "empty quote",
    "not_found": "quote not found in cited chunk",
}


def _check(quote: str, chunk: Chunk) -> tuple[bool, str]:
    c = check_quote(quote, f"{chunk.title}. {chunk.text}")
    return c.ok, REASONS.get(c.reason, c.reason)


def apply_guard(result: DecodeResult, index: dict[str, Chunk]) -> DecodeResult:
    total = ok = 0
    bad: list[str] = []
    for line in result.lines:
        for cit in line.citations:
            total += 1
            chunk = index.get(cit.chunk_id)
            verified, reason = _check(cit.quote, chunk) if chunk else (False, "unknown chunk")
            cit.verified = verified
            if verified:
                ok += 1
            else:
                bad.append(f"[{line.line_id} → {cit.chunk_id}] ({reason}) “{cit.quote}”")
    result.groundedness = GroundednessReport(total_quotes=total, verified_quotes=ok, unverified=bad)
    if total and ok / total < 0.8 and not result.escalate:
        result.escalate = True
        result.escalate_reason = (
            "Groundedness below threshold — too many statements could not be verified "
            "against the source documents. Route to a human reviewer.")
    return result
