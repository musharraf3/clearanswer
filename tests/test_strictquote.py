from unittest import TestCase

from clearanswer.strictquote import check_quote

SOURCE = (
    "Prior authorization is not required for an MRI. Appeals must be filed "
    "within 14 days of the notice. Members do not owe CO-45 amounts."
)


class StrictQuoteTests(TestCase):
    def test_exact_quote_passes(self):
        self.assertEqual(check_quote("Appeals must be filed within 14 days", SOURCE).reason, "exact")

    def test_case_and_punctuation_are_ignored(self):
        self.assertTrue(check_quote("appeals MUST be filed, within 14 days.", SOURCE).ok)

    def test_spelling_variant_passes(self):
        self.assertEqual(
            check_quote("Prior authorisation is not required", SOURCE).reason, "spelling_variant"
        )

    def test_changed_number_fails(self):
        c = check_quote("Appeals must be filed within 30 days", SOURCE)
        self.assertFalse(c.ok)
        self.assertEqual(c.reason, "changes_number")

    def test_dropped_negation_fails(self):
        c = check_quote("Prior authorization is required for an MRI", SOURCE)
        self.assertFalse(c.ok)
        self.assertEqual(c.reason, "changes_negation")

    def test_added_negation_fails(self):
        c = check_quote("Appeals must not be filed within 14 days", SOURCE)
        self.assertFalse(c.ok)
        self.assertEqual(c.reason, "changes_negation")

    def test_swapped_word_fails(self):
        c = check_quote("Appeals may be filed within 14 days", SOURCE)
        self.assertFalse(c.ok)
        self.assertEqual(c.reason, "changes_wording")

    def test_partial_word_fails(self):
        self.assertFalse(check_quote("not required for an MR", SOURCE).ok)

    def test_too_short_and_empty_fail(self):
        self.assertEqual(check_quote("MRI", SOURCE).reason, "too_short")
        self.assertEqual(check_quote("  ", SOURCE).reason, "empty")

    def test_unrelated_text_fails(self):
        self.assertEqual(check_quote("the sky is green today", SOURCE).reason, "not_found")

    def test_quote_that_cuts_off_a_leading_negation_fails(self):
        c = check_quote("documented cor pulmonale", "No documented cor pulmonale on exam.")
        self.assertFalse(c.ok)
        self.assertEqual(c.reason, "cuts_off_negation")
