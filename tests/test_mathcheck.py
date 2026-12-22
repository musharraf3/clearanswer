"""Edge cases for the deterministic math checks, built from synthetic lines.

Two checks raised errors that the plan's own rules don't support:
- oop_max counted every line's cost share toward the in-network out-of-pocket maximum,
  including out-of-network office care. The plan text says the maximum covers in-network
  services; emergency care, and out-of-network clinicians at an in-network hospital, are
  paid at the in-network level and still count.
- duplicate_line called a reversal and a rebill of the same service a duplicate.
"""

import sys
from pathlib import Path
from unittest import TestCase

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clearanswer.corpus import load_plan  # noqa: E402
from clearanswer.mathcheck import check_eob  # noqa: E402

PLAN = load_plan()


def line(line_id, cpt="99213", dos="2026-03-02", network="in", pos="office",
         allowed=200.0, paid=160.0, ded=0.0, copay=0.0, coins=40.0, ncov=0.0):
    return {"line_id": line_id, "date_of_service": dos, "cpt": cpt, "description": "visit",
            "network": network, "place_of_service": pos, "billed": abs(allowed) * 1.5,
            "allowed": allowed, "plan_paid": paid, "deductible": ded, "copay": copay,
            "coinsurance": coins, "not_covered": ncov,
            "patient_resp": round(ded + copay + coins + ncov, 2), "codes": [], "remark_codes": []}


def eob(lines, oop_before=0.0):
    return {"eob_id": "T", "claim_id": "T", "member": "Synthetic Member", "provider": "Synthetic Clinic",
            "oop_used_before": oop_before, "lines": lines, "synthetic": True}


def checks(e):
    return sorted(f.check for f in check_eob(e, PLAN))


class OutOfPocketMaximum(TestCase):
    def test_in_network_care_past_the_maximum_is_an_error(self):
        self.assertIn("oop_max", checks(eob([line("L1", coins=200.0, paid=0.0, allowed=200.0)], 6400.0)))

    def test_out_of_network_office_care_does_not_count_toward_the_in_network_maximum(self):
        got = checks(eob([line("L1", network="out", coins=200.0, paid=0.0, allowed=200.0)], 6400.0))
        self.assertNotIn("oop_max", got)
        self.assertIn("oop_max_out_of_network", got)

    def test_out_of_network_emergency_care_still_counts(self):
        e = eob([line("L1", cpt="99284", network="out", pos="emergency room", copay=150.0, coins=60.0,
                      allowed=500.0, paid=290.0)], 6400.0)
        self.assertIn("oop_max", checks(e))

    def test_out_of_network_clinician_at_an_in_network_hospital_still_counts(self):
        e = eob([line("L1", cpt="00810", network="out", pos="in-network hospital", coins=120.0,
                      allowed=600.0, paid=480.0)], 6450.0)
        self.assertIn("oop_max", checks(e))

    def test_under_the_maximum_raises_nothing(self):
        self.assertEqual(checks(eob([line("L1", network="out")], 100.0)), [])


class Duplicates(TestCase):
    def test_two_identical_charges_are_a_duplicate(self):
        self.assertIn("duplicate_line", checks(eob([line("L1"), line("L2")])))

    def test_reversal_and_rebill_are_not_a_duplicate(self):
        reversal = line("L2", allowed=-200.0, paid=-160.0, coins=-40.0)
        self.assertNotIn("duplicate_line", checks(eob([line("L1"), reversal, line("L3")])))

    def test_charge_reversed_with_no_rebill_is_not_a_duplicate(self):
        reversal = line("L2", allowed=-200.0, paid=-160.0, coins=-40.0)
        self.assertNotIn("duplicate_line", checks(eob([line("L1"), reversal])))

    def test_three_charges_with_one_reversed_is_still_a_duplicate(self):
        reversal = line("L2", allowed=-200.0, paid=-160.0, coins=-40.0)
        self.assertIn("duplicate_line", checks(eob([line("L1"), reversal, line("L3"), line("L4")])))

    def test_partial_adjustment_does_not_hide_two_charges(self):
        partial = line("L3", allowed=-100.0, paid=-80.0, coins=-20.0)
        self.assertIn("duplicate_line", checks(eob([line("L1"), line("L2"), partial])))

    def test_other_network_reversal_does_not_hide_two_charges(self):
        reversal = line("L3", network="out", allowed=-200.0, paid=-160.0, coins=-40.0)
        self.assertIn("duplicate_line", checks(eob([line("L1"), line("L2"), reversal])))


class MissingNetwork(TestCase):
    def test_unknown_status_requires_review_not_definite_maximum_error(self):
        l = line("L1", coins=200.0, paid=0.0, allowed=200.0)
        del l["network"]
        got = checks(eob([l], 6400.0))
        self.assertNotIn("oop_max", got)
        self.assertIn("oop_max_network_unknown", got)
