import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "evals"))

from run_evals import score_lines  # noqa: E402


def result(*rows):
    return SimpleNamespace(
        lines=[SimpleNamespace(line_id=i, category=SimpleNamespace(value=c)) for i, c in rows]
    )


GOLD = {"L1": ["nsa_protected"], "L2": ["copay", "coinsurance"]}


class LineScoringTests(TestCase):
    def test_counts_per_gold_line(self):
        self.assertEqual(score_lines(result(("L1", "nsa_protected"), ("L2", "copay")), GOLD), (2, 2, 0))

    def test_repeated_line_does_not_grow_the_denominator(self):
        # The eob_07 case: one line returned three times with three categories.
        r = result(("L1", "copay"), ("L1", "coinsurance"), ("L1", "possible_error"), ("L2", "copay"))
        self.assertEqual(score_lines(r, GOLD), (1, 2, 2))

    def test_repeat_counts_as_wrong_even_if_one_copy_is_right(self):
        r = result(("L1", "nsa_protected"), ("L1", "copay"), ("L2", "copay"))
        self.assertEqual(score_lines(r, GOLD), (1, 2, 1))

    def test_missing_line_is_wrong_and_unlabeled_rows_are_extra(self):
        r = result(("L2", "coinsurance"), ("L9", "copay"))
        self.assertEqual(score_lines(r, GOLD), (1, 2, 1))
