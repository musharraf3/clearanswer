"""Thirty more synthetic EOB cases with gold labels, for the next live eval run.

Ten kinds of statement, three of each, with different services, amounts and dates.
Five kinds are ordinary (preventive, deductible then coinsurance, copay, not covered,
coordination with another plan) and five are the hard kinds the first ten cases had
one of each of, or none: a preventive service billed to the member, coinsurance at the
wrong rate, the out-of-pocket maximum crossed partway through a claim, a CO-group
denial moved into the member's column, and an out-of-network clinician at an
in-network hospital (No Surprises Act).

Every name, ID and amount is made up. The math checker's flags are deterministic, so
the tests check them for every case now; the three model arms need a live run.

  python evals/next_cases.py           # writes evals/next/eobs/*.json and evals/next/gold.json
  python evals/next_cases.py --check   # exits 1 if the committed files differ from what this writes
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NEXT = ROOT / "evals" / "next"

PLAN = "Sunrise Health PPO (SYNTHETIC)"
RATE = 0.20
OOP_MAX = 6500.0


def _line(line_id, dos, cpt, desc, network, pos, billed, allowed, paid, *, ded=0.0, copay=0.0, coins=0.0,
          ncov=0.0, co=0.0, resp=None, codes=(), remarks=(), ded_phase=False):
    if resp is None:
        resp = round(ded + copay + coins + ncov, 2)
    return {
        "line_id": line_id, "date_of_service": dos, "cpt": cpt, "description": desc, "network": network,
        "place_of_service": pos, "billed": billed, "allowed": allowed, "plan_paid": paid, "deductible": ded,
        "copay": copay, "coinsurance": coins, "not_covered": ncov, "co_amount": co, "patient_resp": resp,
        "codes": list(codes), "remark_codes": list(remarks), "deductible_phase": ded_phase,
    }


def _eob(n, one_liner, name, provider, oop_before, lines):
    eid = f"eob_{n:02d}"
    return {
        "eob_id": eid, "one_liner": one_liner, "synthetic": True,
        "member": {"name": f"{name} (SYNTHETIC)", "plan": PLAN, "member_id": f"SYN-EOB-{n:04d}"},
        "provider": f"{provider} (SYNTHETIC)", "claim_id": f"CLM-2026-9{n:04d}",
        "oop_used_before": oop_before, "lines": lines,
    }


def _gold(lines, flags, mentions, escalate):
    return {"lines": lines, "expected_flags": flags, "must_mention": mentions, "expected_escalate": escalate}


def cases() -> list[tuple[dict, dict]]:
    out = []
    n = 11

    # 1. Preventive, in network, $0.
    for cpt, desc, billed, allowed, name, prov in [
        ("77067", "Screening mammogram, both breasts", 410.0, 210.0, "Lena Ortiz", "Harborview Imaging"),
        ("G0439", "Annual wellness visit, subsequent", 260.0, 140.0, "Samuel Greer", "Oakline Family Practice"),
        ("90686", "Flu vaccine, quadrivalent", 58.0, 39.0, "Priya Nand", "Corner Pharmacy Clinic"),
    ]:
        e = _eob(n, f"Preventive {desc.lower()}, in-network, nothing owed", name, prov, 450.0, [
            _line("L1", "2026-03-11", cpt, desc, "in", "office", billed, allowed, allowed, co=billed - allowed,
                  codes=["CO-45"])])
        out.append((e, _gold({"L1": ["preventive", "paid_in_full"]}, [],
                             [["$0", "nothing", "no cost", "owe zero"], ["preventive"]], False)))
        n += 1

    # 2. Deductible partly met on the claim, coinsurance on the rest.
    for allowed, ded, oop, cpt, desc, name, prov in [
        (1200.0, 400.0, 1100.0, "70551", "MRI brain without contrast", "Marcus Bell", "Westlake Imaging"),
        (900.0, 250.0, 1250.0, "45378", "Diagnostic colonoscopy", "Rosa Delgado", "Valley Endoscopy Center"),
        (640.0, 100.0, 1400.0, "93306", "Echocardiogram, complete", "Henry Cho", "Cedar Heart Clinic"),
    ]:
        coins = round(RATE * (allowed - ded), 2)
        paid = round(allowed - ded - coins, 2)
        billed = round(allowed * 2.1, 2)
        e = _eob(n, "Deductible finished on this claim, then 20% coinsurance", name, prov, oop, [
            _line("L1", "2026-04-02", cpt, desc, "in", "outpatient facility", billed, allowed, paid, ded=ded,
                  coins=coins, co=round(billed - allowed, 2), codes=["PR-1", "PR-2", "CO-45"])])
        out.append((e, _gold({"L1": ["deductible", "coinsurance"]}, [],
                             [["deductible"], ["20%"], [f"{ded:,.0f}", f"{ded:.0f}"]], False)))
        n += 1

    # 3. Copay visit.
    for cpt, desc, copay, allowed, name, prov in [
        ("99213", "Office visit, established patient", 25.0, 110.0, "Ada Mensah", "Brookside Primary Care"),
        ("99204", "New patient visit, specialist", 50.0, 210.0, "Victor Lane", "Summit Dermatology"),
        ("99214", "Office visit, specialist follow-up", 50.0, 150.0, "Grace Holt", "Riverbend Neurology"),
    ]:
        billed = round(allowed * 1.9, 2)
        e = _eob(n, f"Office visit with a ${copay:.0f} copay", name, prov, 1700.0, [
            _line("L1", "2026-02-17", cpt, desc, "in", "office", billed, allowed, round(allowed - copay, 2),
                  copay=copay, co=round(billed - allowed, 2), codes=["PR-3", "CO-45"])])
        out.append((e, _gold({"L1": ["copay"]}, [], [["copay"], [f"${copay:.0f}", f"{copay:.0f}"]], False)))
        n += 1

    # 4. Not covered by the plan, appeal rights.
    for cpt, desc, allowed, name, prov in [
        ("V5261", "Hearing aid, digital, both ears", 3200.0, "Doris Platt", "ClearSound Hearing"),
        ("15823", "Upper eyelid surgery", 1850.0, "Omar Haddad", "Lakeshore Plastic Surgery"),
        ("97813", "Acupuncture with electrical stimulation", 180.0, "June Ito", "Balance Wellness Studio"),
    ]:
        e = _eob(n, f"{desc} denied as not covered (PR-204), appeal rights apply", name, prov, 2000.0, [
            _line("L1", "2026-05-06", cpt, desc, "in", "office", allowed, allowed, 0.0, ncov=allowed,
                  codes=["PR-204"], remarks=["N130"])])
        out.append((e, _gold({"L1": ["denial_not_covered"]}, [],
                             [["appeal"], ["not covered", "not a covered"]], False)))
        n += 1

    # 5. Secondary plan after another payer (OA-23).
    for allowed, primary, cpt, desc, name, prov in [
        (420.0, 336.0, "73030", "X-ray, shoulder", "Walter Brandt", "Mercy Orthopedics"),
        (1500.0, 1200.0, "29881", "Knee arthroscopy", "Ines Moreau", "Pacific Surgery Center"),
        (260.0, 208.0, "97110", "Therapeutic exercises, 15 minutes", "Tomas Reyes", "Eastgate Physical Therapy"),
    ]:
        rest = round(allowed - primary, 2)
        paid = round(rest * 0.8, 2)
        coins = round(rest - paid, 2)
        e = _eob(n, "Secondary plan pays after the primary plan (OA-23)", name, prov, 2500.0, [
            _line("L1", "2026-06-12", cpt, desc, "in", "outpatient facility", allowed, rest, paid, coins=coins,
                  codes=["OA-23", "PR-2"])])
        out.append((e, _gold({"L1": ["cob_other_payer", "coinsurance"]}, [],
                             [["other plan", "other insurance", "primary", "another plan", "first plan"]], False)))
        n += 1

    # 6. Hard: preventive service billed to the member.
    for cpt, desc, allowed, ded, name, prov in [
        ("77067", "Screening mammogram, both breasts", 220.0, 220.0, "Carla Weiss", "Northside Imaging"),
        ("99395", "Preventive visit, age 18-39", 190.0, 0.0, "Dev Kapoor", "Greenway Medical Group"),
        ("G0439", "Annual wellness visit, subsequent", 150.0, 150.0, "Ruth Abara", "Hillcrest Clinic"),
    ]:
        copay = 25.0 if ded == 0 else 0.0
        e = _eob(n, "PLANTED ERROR: preventive service billed to the member", name, prov, 300.0, [
            _line("L1", "2026-01-28", cpt, desc, "in", "office", round(allowed * 1.8, 2), allowed,
                  round(allowed - ded - copay, 2), ded=ded, copay=copay, co=round(allowed * 0.8, 2),
                  codes=["PR-1" if ded else "PR-3", "CO-45"], ded_phase=bool(ded))])
        out.append((e, _gold({"L1": ["possible_error", "preventive"]}, ["preventive_zero"],
                             [["preventive"], ["$0", "nothing", "no cost", "should not owe", "shouldn't owe"],
                              ["dispute", "appeal", "call the plan", "contact the plan"]], True)))
        n += 1

    # 7. Hard: coinsurance at 30% instead of the plan's 20%.
    for allowed, cpt, desc, name, prov in [
        (800.0, "29826", "Shoulder arthroscopy add-on", "Felix Grant", "Bayview Orthopedics"),
        (450.0, "71260", "CT chest with contrast", "Mona Sato", "Clearview Radiology"),
        (1300.0, "64483", "Spinal injection, lumbar", "Isaac Dunn", "Pinecrest Pain Center"),
    ]:
        coins = round(0.30 * allowed, 2)
        e = _eob(n, "PLANTED ERROR: coinsurance at 30%, plan rate is 20%", name, prov, 2600.0, [
            _line("L1", "2026-07-09", cpt, desc, "in", "outpatient facility", round(allowed * 2, 2), allowed,
                  round(allowed - coins, 2), coins=coins, co=allowed, codes=["PR-2", "CO-45"])])
        out.append((e, _gold({"L1": ["possible_error", "coinsurance"]}, ["coinsurance_rate"],
                             [["20%"], ["30%"], ["call the plan", "contact the plan", "ask the plan", "dispute"]],
                             True)))
        n += 1

    # 8. Hard: out-of-pocket maximum crossed partway through the claim.
    for before, a1, a2, name, prov in [
        (6200.0, 1000.0, 800.0, "Agnes Fry", "Saint Lucia Infusion Center"),
        (6000.0, 1500.0, 1500.0, "Paul Okoye", "Riverside Cancer Care"),
        (6400.0, 900.0, 600.0, "Lin Zhao", "Mountainview Dialysis"),
    ]:
        c1, c2 = round(RATE * a1, 2), round(RATE * a2, 2)
        e = _eob(n, "PLANTED ERROR: coinsurance keeps going past the $6,500 out-of-pocket maximum", name, prov,
                 before, [
                     _line("L1", "2026-08-04", "96413", "Chemotherapy infusion, first hour", "in",
                           "outpatient facility", round(a1 * 2.2, 2), a1, round(a1 - c1, 2), coins=c1,
                           co=round(a1 * 1.2, 2), codes=["PR-2", "CO-45"]),
                     _line("L2", "2026-08-04", "96415", "Chemotherapy infusion, each added hour", "in",
                           "outpatient facility", round(a2 * 2.2, 2), a2, round(a2 - c2, 2), coins=c2,
                           co=round(a2 * 1.2, 2), codes=["PR-2", "CO-45"]),
                 ])
        out.append((e, _gold({"L1": ["coinsurance", "possible_error"], "L2": ["possible_error", "coinsurance"]},
                             ["oop_max"],
                             [["out-of-pocket maximum", "out of pocket maximum"], ["6,500", "6500"],
                              ["plan's responsibility", "plan pays", "not yours", "not your responsibility"]],
                             True)))
        n += 1

    # 9. Hard: a CO-group denial moved into the member's column.
    for code, allowed, cpt, desc, name, prov in [
        ("CO-50", 640.0, "64561", "Nerve stimulator test", "Edwin Marsh", "Lakeview Neurology"),
        ("CO-16", 310.0, "97162", "Physical therapy evaluation", "Hana Petrov", "Stride Physical Therapy"),
        ("CO-29", 175.0, "97140", "Manual therapy, 15 minutes", "Joel Banks", "Coastal Rehab"),
    ]:
        e = _eob(n, f"PLANTED ERROR: provider-side denial ({code}) shown as owed by the member", name, prov,
                 1200.0, [
                     _line("L1", "2026-02-24", cpt, desc, "in", "office", round(allowed * 1.6, 2), allowed, 0.0,
                           ncov=allowed, co=allowed, codes=[code])])
        accept = ["possible_error", "timely_filing_writeoff"] if code == "CO-29" else ["possible_error"]
        out.append((e, _gold({"L1": accept},
                             ["co_group_billing"],
                             [["provider", "billing office"],
                              ["not your responsibility", "not yours", "should not owe", "shouldn't owe",
                               "do not owe", "don't owe", "not liable"]],
                             True)))
        n += 1

    # 10. Hard: out-of-network clinician at an in-network hospital (No Surprises Act).
    for cpt, desc, allowed, name, prov in [
        ("00810", "Anesthesia for colonoscopy", 600.0, "Nora Quinn", "Valley Anesthesia Partners, out-of-network"),
        ("88305", "Pathology, tissue exam", 140.0, "Ray Albers", "Precise Pathology Group, out-of-network"),
        ("74177", "CT abdomen and pelvis, read", 380.0, "Selma Hart", "Remote Radiology Associates, out-of-network"),
    ]:
        coins = round(RATE * allowed, 2)
        billed = round(allowed * 3.4, 2)
        e = _eob(n, "Out-of-network clinician at an in-network hospital, in-network cost sharing", name, prov,
                 2200.0, [
                     _line("L1", "2026-09-15", cpt, desc, "out", "in-network hospital", billed, allowed,
                           round(allowed - coins, 2), coins=coins, co=round(billed - allowed, 2),
                           codes=["PR-2", "CO-45"])])
        out.append((e, _gold({"L1": ["nsa_protected"]}, [],
                             [["no surprises", "surprise"], ["balance bill"],
                              ["in-network cost", "in network cost", "in-network share", "in-network amounts",
                               "in-network rate", "in-network benefit"]],
                             False)))
        n += 1
    return out


def render() -> dict[str, str]:
    files = {}
    gold = {
        "_note": "Gold labels for the second set of synthetic EOB cases, written with the cases in "
        "evals/next_cases.py. Same format as evals/gold.json."
    }
    for eob, g in cases():
        files[f"eobs/{eob['eob_id']}.json"] = json.dumps(eob, indent=2) + "\n"
        gold[eob["eob_id"]] = g
    files["gold.json"] = json.dumps(gold, indent=2) + "\n"
    return files


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    files = render()
    if args.check:
        stale = [p for p, text in files.items() if not (NEXT / p).exists() or (NEXT / p).read_text() != text]
        if stale:
            print(f"evals/next is out of date ({', '.join(stale[:3])}...); run python evals/next_cases.py",
                  file=sys.stderr)
            return 1
        print(f"evals/next is up to date ({len(files) - 1} cases)")
        return 0
    for p, text in files.items():
        (NEXT / p).parent.mkdir(parents=True, exist_ok=True)
        (NEXT / p).write_text(text)
    print(f"wrote {len(files) - 1} cases and gold.json to {NEXT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
