import subprocess
import sys
from pathlib import Path
from unittest import TestCase

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "evals"))

from significance import cases_needed, mcnemar_exact, sign_flip_exact  # noqa: E402


class SignificanceTests(TestCase):
    def test_one_disagreement_is_never_significant(self):
        self.assertEqual(mcnemar_exact(0, 1), 1.0)

    def test_six_one_way_disagreements_are_the_smallest_significant_count(self):
        self.assertGreater(mcnemar_exact(0, 5), 0.05)
        self.assertLess(mcnemar_exact(0, 6), 0.05)

    def test_sign_flip_all_one_way(self):
        self.assertAlmostEqual(sign_flip_exact([1.0] * 10), 2 / 1024)
        self.assertEqual(sign_flip_exact([0.0, 0.0]), 1.0)

    def test_cases_needed(self):
        self.assertIsNone(cases_needed(0.1, 0.1))
        self.assertGreater(cases_needed(0.04, 0.2), cases_needed(0.08, 0.2))

    def test_report_is_up_to_date(self):
        done = subprocess.run([sys.executable, str(ROOT / "evals" / "significance.py"), "--check"],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
