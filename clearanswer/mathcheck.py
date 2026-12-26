"""Deterministic math verification — the anti-black-box core.

Every dollar on the EOB is re-computed in plain Python BEFORE the model sees it.
The model explains; it never does arithmetic. Findings are injected into the
model's context and always shown to the user verbatim.

Checks:
  line_arithmetic   allowed - plan_paid == deductible + copay + coinsurance + not_covered
  coinsurance_rate  coinsurance ≈ plan rate × (allowed - deductible_applied), in-network
  duplicate_line    same CPT + same date of service charged twice, after reversals are netted out
  preventive_zero   ACA preventive services should cost the member $0 in-network
  co_group_billing  CO-group adjustments are provider write-offs — member never owes them
  oop_max           running in-network out-of-pocket total vs the plan's OOP maximum
  oop_max_out_of_network
                    only out-of-network office-type care takes the total past the maximum:
                    a warning, because that care doesn't count toward the in-network maximum
  deductible_max    when the EOB states the deductible already met this year
                    (``deductible_used_before``), in-network deductible charged on this claim
                    must not take the year's total past the plan's deductible
"""

from __future__ import annotations

from collections import Counter, defaultdict
from math import isfinite

from .models import MathFinding, Severity

TOL = 0.01

# Out-of-network lines in these settings are paid at the in-network level (emergency care,
# and out-of-network clinicians working at an in-network hospital), so their cost share
# counts toward the in-network out-of-pocket maximum.
IN_NETWORK_LEVEL_SETTINGS = {"emergency room", "in-network hospital"}


def _counts_toward_in_network_max(line: dict) -> bool:
    network = str(line.get("network", "")).strip().lower()
    if network == "in":
        return True
    return network == "out" and str(line.get("place_of_service", "")).strip().lower() in IN_NETWORK_LEVEL_SETTINGS


def _is_reversal(line: dict) -> bool:
    return _f(line.get("allowed")) < 0 or _f(line.get("plan_paid")) < 0


_REVERSAL_FIELDS = ("allowed", "plan_paid", "deductible", "copay", "coinsurance", "not_covered", "patient_resp")


def _amount_signature(line: dict, sign: int = 1) -> tuple:
    # A reversal must negate the same financial line, not merely share CPT/date.
    return (str(line.get("network", "")).strip().lower(),
            str(line.get("place_of_service", "")).strip().lower(),
            *(round(sign * _f(line.get(k)), 2) for k in _REVERSAL_FIELDS))


def _f(x) -> float:
    return round(float(x or 0.0), 2)


def check_eob(eob: dict, plan: dict) -> list[MathFinding]:
    findings: list[MathFinding] = []
    lines = eob["lines"]

    # Net at most one exact financially opposite charge per reversal. A partial
    # adjustment or a different line on the same date cannot hide two charges.
    charges = defaultdict(Counter)
    reversals = defaultdict(Counter)
    for l in lines:
        key = (l["cpt"], l["date_of_service"])
        if _is_reversal(l):
            reversals[key][_amount_signature(l, -1)] += 1
        else:
            charges[key][_amount_signature(l)] += 1
    for (cpt, dos), counts in charges.items():
        n = sum((counts - reversals[(cpt, dos)]).values())
        if n > 1:
            ids = [l["line_id"] for l in lines if l["cpt"] == cpt and l["date_of_service"] == dos]
            findings.append(MathFinding(
                line_id=",".join(ids), check="duplicate_line", severity=Severity.ERROR,
                detail=f"CPT {cpt} on {dos} appears {n} times. Duplicate billing is one of the "
                       f"most common EOB errors — ask the provider for an itemized bill."))

    deductible_max = _f(plan.get("deductible_individual", 0))
    prior = eob.get("deductible_used_before")
    deductible_known = (type(prior) in (int, float) and 0 <= prior <= deductible_max
                        and isfinite(prior))
    if "deductible_used_before" in eob and not deductible_known:
        findings.append(MathFinding(
            line_id=None, check="deductible_prior_unverified", severity=Severity.WARNING,
            detail="The reported prior deductible is missing, invalid or above this synthetic plan limit. "
                   "Confirm the plan-year accumulator before attributing any excess to this claim."))
    deductible_before = _f(prior) if deductible_known else 0.0
    deductible_total = deductible_before
    deductible_lines: list[str] = []

    oop_before = _f(eob.get("oop_used_before", 0))
    oop_total = oop_before
    oop_all_lines = oop_before
    unknown_network_share = 0.0

    for l in lines:
        allowed, paid = _f(l["allowed"]), _f(l["plan_paid"])
        ded, copay, coins = _f(l.get("deductible", 0)), _f(l.get("copay", 0)), _f(l.get("coinsurance", 0))
        ncov, resp = _f(l.get("not_covered", 0)), _f(l["patient_resp"])
        lid = l["line_id"]

        expected_resp = round(ded + copay + coins + ncov, 2)
        if abs(resp - expected_resp) > TOL:
            findings.append(MathFinding(
                line_id=lid, check="line_arithmetic", severity=Severity.ERROR,
                detail="The 'you owe' amount does not equal deductible + copay + coinsurance + "
                       "not-covered for this line. Ask the plan to re-explain this amount.",
                expected=expected_resp, actual=resp))

        if abs((allowed - paid) - expected_resp) > TOL and abs(resp - expected_resp) <= TOL:
            findings.append(MathFinding(
                line_id=lid, check="line_arithmetic", severity=Severity.WARNING,
                detail="Allowed amount minus plan payment does not match the member portion; "
                       "part of the charge may have been adjusted without an explanation code.",
                expected=round(allowed - paid, 2), actual=expected_resp))

        if coins > 0 and l.get("network") == "in" and not l.get("deductible_phase"):
            rate = plan["coinsurance_rate_in_network"]
            exp_coins = round(rate * (allowed - ded), 2)
            if abs(coins - exp_coins) > 0.5:
                findings.append(MathFinding(
                    line_id=lid, check="coinsurance_rate", severity=Severity.WARNING,
                    detail=f"Coinsurance differs from the plan's in-network rate "
                           f"({int(rate*100)}% of allowed after deductible).",
                    expected=exp_coins, actual=coins))

        if l["cpt"] in set(plan["preventive_cpts"]) and l.get("network") == "in" and resp > 0:
            findings.append(MathFinding(
                line_id=lid, check="preventive_zero", severity=Severity.ERROR,
                detail="This is an ACA preventive service — in-network members should owe $0. "
                       "This charge is worth disputing.",
                expected=0.0, actual=resp))

        for code in l.get("codes", []):
            if code.startswith("CO-") and resp > 0 and _f(l.get("co_amount", 0)) > 0:
                if abs(resp - _f(l.get("co_amount", 0))) <= TOL:
                    findings.append(MathFinding(
                        line_id=lid, check="co_group_billing", severity=Severity.ERROR,
                        detail=f"Adjustment {code} is a CO (contractual obligation) group code — "
                               f"the provider writes this off. It should never appear as an "
                               f"amount you owe.", expected=0.0, actual=resp))

        if ded and _counts_toward_in_network_max(l):
            deductible_total = round(deductible_total + ded, 2)
            if ded > 0:
                deductible_lines.append(lid)

        share = ded + copay + coins
        oop_all_lines = round(oop_all_lines + share, 2)
        if _counts_toward_in_network_max(l):
            oop_total = round(oop_total + share, 2)
        elif str(l.get("network", "")).strip().lower() not in {"in", "out"}:
            unknown_network_share = round(unknown_network_share + share, 2)

    if deductible_known and round(deductible_total * 100) > round(deductible_max * 100):
        left = max(0.0, round(deductible_max - deductible_before, 2))
        over = round(deductible_total - deductible_max, 2)
        findings.append(MathFinding(
            line_id=",".join(deductible_lines) or None, check="deductible_max",
            severity=Severity.ERROR,
            detail=f"This claim charges ${deductible_total - deductible_before:,.2f} toward the "
                   f"deductible, but only ${left:,.2f} of the plan's ${deductible_max:,.2f} "
                   f"deductible was left (${deductible_before:,.2f} already met this year). "
                   f"The ${over:,.2f} above it may need reprocessing at the applicable after-deductible rate. "
                   f"Ask the plan to verify the deductible accumulator and claim processing.",
            expected=deductible_max, actual=deductible_total))

    oop_max = _f(plan["oop_max_individual"])
    if oop_total > oop_max + TOL:
        findings.append(MathFinding(
            line_id=None, check="oop_max", severity=Severity.ERROR,
            detail=f"Your running out-of-pocket total (${oop_total:,.2f}, including "
                   f"${oop_before:,.2f} already used this year) exceeds the plan's "
                   f"${oop_max:,.2f} out-of-pocket maximum. Amounts above the maximum "
                   f"are the plan's responsibility, not yours.",
            expected=oop_max, actual=oop_total))
    elif unknown_network_share and oop_all_lines > oop_max + TOL:
        findings.append(MathFinding(
            line_id=None, check="oop_max_network_unknown", severity=Severity.WARNING,
            detail="The network status of some lines is unknown; confirm which costs count toward "
                   "the in-network maximum before drawing a conclusion.",
            expected=oop_max, actual=oop_all_lines))
    elif oop_all_lines > oop_max + TOL:
        findings.append(MathFinding(
            line_id=None, check="oop_max_out_of_network", severity=Severity.WARNING,
            detail=f"Counting out-of-network care, your running total (${oop_all_lines:,.2f}) is "
                   f"past the plan's ${oop_max:,.2f} out-of-pocket maximum, but the maximum covers "
                   f"in-network services, so the out-of-network share likely still applies. Ask the "
                   f"plan whether it has a separate out-of-network maximum.",
            expected=oop_max, actual=oop_all_lines))

    return findings
