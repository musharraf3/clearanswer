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


class MeaningChangeRegressionTests(TestCase):
    """Quotes that look close to the source but change what it says."""

    def assert_rejected(self, quote, source, reason):
        c = check_quote(quote, source)
        self.assertFalse(c.ok, f"{quote!r} was verified against {source!r}")
        self.assertEqual(c.reason, reason)

    def test_word_that_flips_meaning_is_not_a_spelling_variant(self):
        for src, quote in [
            ("The member is ineligible for coverage.", "member is eligible for coverage"),
            ("Patient has hypotension and edema.", "patient has hypertension and edema"),
            ("The claim is incomplete as submitted.", "the claim is complete as submitted"),
            ("Symptoms increased after the dose.", "symptoms decreased after the dose"),
            ("The claim was filed on time.", "the claim was filled on time"),
            ("The service is uncovered under this plan.", "the service is covered under this plan"),
        ]:
            with self.subTest(quote=quote):
                self.assert_rejected(quote, src, "changes_wording")

    def test_sign_on_a_number_is_kept(self):
        self.assert_rejected("dose changed by 5 mg daily", "Dose changed by -5 mg daily.", "changes_number")
        self.assert_rejected("dose changed by -5 mg daily", "Dose changed by 5 mg daily.", "changes_number")
        self.assert_rejected("weight change of 2.5 kg noted", "Weight change of -2.5 kg noted.", "changes_number")

    def test_decimal_point_is_kept(self):
        self.assert_rejected("BMI is 15 times the reference", "BMI is 1.5 times the reference.", "changes_number")

    def test_comparison_operator_is_kept(self):
        for src, quote in [
            ("Systolic pressure <140 on two visits.", "systolic pressure >140 on two visits"),
            ("A1c >= 9.0 percent recorded.", "A1c <= 9.0 percent recorded"),
            ("A1c >= 9.0 percent recorded.", "A1c > 9.0 percent recorded"),
            ("A1c ≥ 9.0 percent recorded.", "A1c 9.0 percent recorded"),
        ]:
            with self.subTest(quote=quote):
                self.assert_rejected(quote, src, "changes_operator")

    def test_quote_inside_a_negated_clause_fails(self):
        for src, quote in [
            ("No evidence of chest pain at rest today.", "chest pain at rest"),
            ("Patient denies any history of chest pain at rest.", "history of chest pain at rest"),
            ("Prior authorization is not required for an MRI.", "required for an MRI"),
            ("The member is not currently enrolled in hospice.", "currently enrolled in hospice"),
        ]:
            with self.subTest(quote=quote):
                self.assert_rejected(quote, src, "cuts_off_negation")

    def test_spelling_variant_inside_a_negated_clause_fails(self):
        self.assert_rejected(
            "authorisation required for an MRI", "No authorization required for an MRI.", "cuts_off_negation"
        )


class MeaningKeptTests(TestCase):
    """Quotes that differ only in ways that do not change meaning still pass."""

    def test_explicit_spelling_variants_pass(self):
        for src, quote in [
            ("Prior authorisation is required for this service.", "prior authorization is required for this service"),
            ("Haemoglobin was 9.2 g/dL at the centre.", "hemoglobin was 9.2 g/dL at the center"),
            ("The visit was cancelled by the clinic.", "the visit was canceled by the clinic"),
            ("Paediatric oedema was noted on exam.", "pediatric edema was noted on exam"),
            ("Her behaviour was reviewed in the programme.", "her behavior was reviewed in the program"),
        ]:
            with self.subTest(quote=quote):
                self.assertTrue(check_quote(quote, src).ok)

    def test_formatting_that_keeps_the_value_passes(self):
        for src, quote in [
            ("Total billed was $1,250.00 for the visit.", "billed was $1250.00 for the visit"),
            ("Range 10-20 mg per day was used.", "10-20 mg per day"),
            ("A1c ≥ 9.0 percent recorded.", "A1c >= 9.0 percent recorded"),
            ("Dose of +/-5 mg was allowed.", "+/-5 mg was allowed"),
        ]:
            with self.subTest(quote=quote):
                self.assertTrue(check_quote(quote, src).ok)

    def test_negation_in_an_earlier_sentence_does_not_block(self):
        self.assertTrue(check_quote("chest pain at rest", "No fever. Patient reports chest pain at rest.").ok)


class SecondReviewRegressionTests(TestCase):
    """Signed amounts, other math symbols, long negation reach, sentence breaks."""

    def assertFails(self, quote, source, reason):
        c = check_quote(quote, source)
        self.assertFalse(c.ok, quote)
        self.assertEqual(c.reason, reason, quote)

    def test_sign_on_an_amount_is_kept(self):
        for quote, src in [
            ("refund of -$50 was issued", "A refund of $50 was issued."),
            ("refund of $50 was issued", "A refund of -$50 was issued."),
            ("refund of $50 was issued", "A refund of $-50 was issued."),
            ("refund of −$50 was issued", "A refund of $50 was issued."),
            ("adjustment of $20 applied", "An adjustment of ($20) applied."),
            ("adjustment of 20 applied", "An adjustment of $20 applied."),
        ]:
            with self.subTest(quote=quote):
                self.assertFails(quote, src, "changes_number")

    def test_sign_after_or_before_the_currency_symbol_is_the_same_amount(self):
        self.assertTrue(check_quote("refund of $-50 was issued", "A refund of -$50 was issued.").ok)
        self.assertTrue(check_quote("refund of -€50 was issued", "A refund of €-50 was issued.").ok)

    def test_other_math_symbols_are_kept(self):
        for quote, src in [
            ("eGFR ≈ 60 at baseline", "eGFR 60 at baseline."),
            ("eGFR 60 at baseline", "eGFR ≈ 60 at baseline."),
            ("A1c ≠ 7 percent", "A1c = 7 percent."),
            ("A1c != 7 percent", "A1c = 7 percent."),
            ("titer ≪ 1 in 40", "titer < 1 in 40."),
            ("dose ~ 5 mg daily", "dose 5 mg daily."),
        ]:
            with self.subTest(quote=quote):
                self.assertFails(quote, src, "changes_operator")

    def test_other_forms_of_the_same_symbol_pass(self):
        for quote, src in [
            ("A1c ⩽ 7 percent", "A1c ≤ 7 percent."),
            ("A1c != 7 percent", "A1c ≠ 7 percent."),
            ("eGFR ≈ 60 at baseline", "eGFR ≈ 60 at baseline."),
        ]:
            with self.subTest(quote=quote):
                self.assertTrue(check_quote(quote, src).ok)

    def test_negation_further_back_in_the_clause_blocks(self):
        for quote, src in [
            (
                "cover dental implants for members",
                "The plan does not, under the terms of this policy, cover dental implants for members.",
            ),
            ("dental implants are listed here", "Not covered: dental implants are listed here."),
            (
                "evidence of acute ischemia on the tracing",
                "There was no clear and convincing evidence of acute ischemia on the tracing.",
            ),
        ]:
            with self.subTest(quote=quote):
                self.assertFails(quote, src, "cuts_off_negation")

    def test_contrast_word_or_new_clause_ends_the_negation(self):
        for quote, src in [
            ("covered out of network", "Not covered in network, but covered out of network."),
            ("imaging is covered with approval", "Labs are not covered; imaging is covered with approval."),
            ("chest pain at rest", "No fever. Patient reports chest pain at rest."),
        ]:
            with self.subTest(quote=quote):
                self.assertTrue(check_quote(quote, src).ok)

    def test_quote_that_joins_two_sentences_fails(self):
        for quote, src in [
            ("the service is covered prior authorization is required",
             "The service is covered. Prior authorization is required."),
            ("the claim was denied the appeal was approved",
             "The claim was denied!\nThe appeal was approved."),
            ("coverage ends on Friday renewal",
             "Coverage ends on Friday\n\nRenewal opens in March."),
        ]:
            with self.subTest(quote=quote):
                self.assertFails(quote, src, "crosses_sentence")

    def test_quote_that_keeps_the_break_or_an_abbreviation_passes(self):
        for quote, src in [
            ("the service is covered. Prior authorization is required",
             "The service is covered. Prior authorization is required."),
            ("visit with Dr. Smith on Monday", "A visit with Dr. Smith on Monday."),
            ("results e.g. the lab panel", "See results, e.g. the lab panel."),
        ]:
            with self.subTest(quote=quote):
                self.assertTrue(check_quote(quote, src).ok)


class NumericFormatRegressionTests(TestCase):
    """Separators inside ranges, fractions, ratios, times and decimal commas."""

    def assertFails(self, quote, source):
        c = check_quote(quote, source)
        self.assertFalse(c.ok, f"{quote!r} passed as {c.reason}")

    def test_dropped_or_changed_separator_fails(self):
        for quote, src in [
            ("take 1 2 tablet daily", "Take 1/2 tablet daily."),
            ("take 12 tablet daily", "Take 1/2 tablet daily."),
            ("take 12 tablet daily", "Take ½ tablet daily."),
            ("dose of 10 20 mg", "A dose of 10-20 mg."),
            ("dose of 1020 mg", "A dose of 10-20 mg."),
            ("dose of 10 20 mg", "A dose of 10 - 20 mg."),
            ("dose of 10/20 mg", "A dose of 10-20 mg."),
            ("blood pressure 120 80", "Blood pressure 120/80."),
            ("blood pressure 12080", "Blood pressure 120/80."),
            ("ratio of 5 1", "A ratio of 5:1."),
            ("dose of 15 mg", "A dose of 1,5 mg."),
            ("dose of 1.5 mg", "A dose of 1,5 mg."),
            ("starts at 10 30", "Starts at 10:30."),
            ("starts at 1030", "Starts at 10:30."),
            ("copay of $10 $20", "A copay of $10-$20."),
            ("copay of $1020", "A copay of $10-$20."),
            ("payment of $5 month", "A payment of $5/month."),
        ]:
            with self.subTest(quote=quote, source=src):
                self.assertFails(quote, src)

    def test_same_value_in_another_form_passes(self):
        for quote, src in [
            ("take 1/2 tablet daily", "Take ½ tablet daily."),
            ("take 1/2 tablet daily", "Take 1⁄2 tablet daily."),
            ("dose of 10-20 mg", "A dose of 10–20 mg."),
            ("dose of 10-20 mg", "A dose of 10-20 mg."),
            ("blood pressure 120/80", "Blood pressure 120/80."),
            ("starts at 10:30", "Starts at 10:30."),
            ("limit of $1000 per year", "A limit of $1,000 per year."),
            ("limit of $1,000,000 per year", "A limit of $1000000 per year."),
            ("copay of $10-$20", "A copay of $10–$20."),
        ]:
            with self.subTest(quote=quote, source=src):
                self.assertTrue(check_quote(quote, src).ok, quote)

    def test_qualifiers_cannot_be_lost_at_spacing_or_quote_edges(self):
        for quote, src in [
            ("dose is 5 mg daily", "Dose is .5 mg daily."),
            ("increase was 5 over baseline", "Increase was 5 % over baseline."),
            ("dose is 10 20 mg", "Dose is 10- 20 mg."),
            ("take 1 2 tablet daily", "Take 1 /2 tablet daily."),
            ("charge was $50 today", "Charge was ( $50 ) today."),
            ("140 mm Hg", "Reading was <140 mm Hg."),
            ("payment of $5", "A payment of $5/month is due."),
        ]:
            with self.subTest(quote=quote, source=src):
                self.assertFails(quote, src)

    def test_alternative_spacing_retains_the_same_qualifiers(self):
        for quote, src in [
            ("dose is 0.5 mg daily", "Dose is .5 mg daily."),
            ("increase was 5% over baseline", "Increase was 5 % over baseline."),
            ("charge was ($50) today", "Charge was ( $50 ) today."),
            ("<140 mm Hg", "Reading was <140 mm Hg."),
            ("payment of $5/month", "A payment of $5/month is due."),
        ]:
            with self.subTest(quote=quote, source=src):
                self.assertTrue(check_quote(quote, src).ok, quote)
