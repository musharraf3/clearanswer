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


class DeductibleCap(TestCase):
    """The deductible can be charged only up to what is left of it this year."""

    def ded_line(self, lid, ded, network="in", pos="office"):
        return line(lid, network=network, pos=pos, allowed=ded, paid=0.0, ded=ded, coins=0.0)

    def with_used(self, lines, used):
        e = eob(lines)
        e["deductible_used_before"] = used
        return e

    def test_deductible_past_the_plan_amount_is_an_error(self):
        e = self.with_used([self.ded_line("L1", 400.0)], 1300.0)
        found = [f for f in check_eob(e, PLAN) if f.check == "deductible_max"]
        self.assertEqual(len(found), 1)
        self.assertEqual((found[0].expected, found[0].actual), (1500.0, 1700.0))
        self.assertIn("only $200.00", found[0].detail)
        self.assertIn("$200.00 above it", found[0].detail)
        self.assertEqual(found[0].line_id, "L1")

    def test_exactly_meeting_the_deductible_is_fine(self):
        e = self.with_used([self.ded_line("L1", 200.0)], 1300.0)
        self.assertNotIn("deductible_max", checks(e))

    def test_lines_add_up_across_the_claim(self):
        e = self.with_used([self.ded_line("L1", 150.0), self.ded_line("L2", 150.0, pos="lab")], 1300.0)
        found = [f for f in check_eob(e, PLAN) if f.check == "deductible_max"]
        self.assertEqual(found[0].line_id, "L1,L2")

    def test_out_of_network_office_deductible_does_not_count(self):
        e = self.with_used([self.ded_line("L1", 400.0, network="out")], 1300.0)
        self.assertNotIn("deductible_max", checks(e))

    def test_emergency_care_out_of_network_counts(self):
        e = self.with_used([self.ded_line("L1", 400.0, network="out", pos="emergency room")], 1300.0)
        self.assertIn("deductible_max", checks(e))

    def test_reversal_nets_out(self):
        rev = self.ded_line("L2", -400.0)
        rev["plan_paid"] = 0.0
        e = self.with_used([self.ded_line("L1", 400.0), rev, self.ded_line("L3", 200.0)], 1300.0)
        self.assertNotIn("deductible_max", checks(e))

    def test_unknown_prior_deductible_is_not_guessed(self):
        e = eob([self.ded_line("L1", 1600.0)])
        self.assertNotIn("deductible_max", checks(e))

    def test_invalid_prior_is_review_only_not_zero_or_silent_pass(self):
        for bad in (None, "", "1300", True, -1, float("nan"), float("inf"), 1600, 10**400):
            with self.subTest(prior=bad):
                got = checks(self.with_used([self.ded_line("L1", 1600.0)], bad))
                self.assertNotIn("deductible_max", got)
                self.assertIn("deductible_prior_unverified", got)

    def test_prior_above_limit_does_not_blame_current_zero_deductible(self):
        got = checks(self.with_used([line("L1")], 1600.0))
        self.assertNotIn("deductible_max", got)
        self.assertIn("deductible_prior_unverified", got)

    def test_one_cent_above_cap_counts(self):
        got = checks(self.with_used([self.ded_line("L1", 200.01)], 1300.0))
        self.assertIn("deductible_max", got)

    def test_bundled_eobs_do_not_state_the_prior_deductible(self):
        import glob
        import json
        files = glob.glob(str(ROOT / "examples" / "eobs" / "*.json"))
        files += glob.glob(str(ROOT / "evals" / "next" / "eobs" / "*.json"))
        self.assertTrue(files)
        for f in files:
            self.assertNotIn("deductible_used_before", json.loads(Path(f).read_text()))
