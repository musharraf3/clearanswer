"""Nothing that grades a case may reach the model that is graded on it.

The first recorded runs broke this twice: each case's scenario one-liner went
into the prompt (on four of the ten it named the planted error), and the skill
pack's examples carried the amounts, provider or codes of three evaluation
cases. These tests build the exact prompts a live run would send, for every
case in both sets and every arm, and fail if either kind of leak comes back.
No API key and no network.
"""

import json
import re
import sys
from pathlib import Path
from unittest import TestCase, mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clearanswer import agent, pipeline  # noqa: E402

FIXTURES = sorted((ROOT / "examples" / "eobs").glob("*.json")) + sorted(
    (ROOT / "evals" / "next" / "eobs").glob("*.json")
)
CASES = [json.loads(p.read_text(encoding="utf-8")) for p in FIXTURES]
GOLD = {
    **json.loads((ROOT / "evals" / "gold.json").read_text(encoding="utf-8")),
    **json.loads((ROOT / "evals" / "next" / "gold.json").read_text(encoding="utf-8")),
}
# Words that only grading material uses. None belongs in a member's statement.
GRADING_WORDS = re.compile(
    r"planted|one_liner|expected_flags|expected_escalate|must_mention|gold", re.IGNORECASE
)
AMOUNT_FIELDS = ("billed", "allowed", "plan_paid", "deductible", "copay", "coinsurance",
                 "not_covered", "co_amount", "patient_resp")


def _money(text: str) -> set[float]:
    return {float(m.replace(",", "")) for m in re.findall(r"\$(\d[\d,]*(?:\.\d+)?)", text)}


class PromptLeakTests(TestCase):
    def test_forty_cases_in_both_sets(self):
        self.assertEqual(len(CASES), 40)
        self.assertEqual({c["eob_id"] for c in CASES}, {k for k in GOLD if not k.startswith("_")})

    def test_no_scenario_label_or_grading_words_in_any_prompt(self):
        for case in CASES:
            for arm in agent.ARMS:
                p = pipeline.build_prompts(case, arm)
                text = p["system"] + "\n" + p["user"]
                self.assertFalse(case["one_liner"] in text, (case["eob_id"], arm))
                hit = GRADING_WORDS.search(text)
                self.assertIsNone(hit, (case["eob_id"], arm, hit and hit.group(0)))

    def test_every_fixture_only_key_is_dropped(self):
        for case in CASES:
            document = pipeline.build_prompts(case, "worker")["user"].split("\n\n", 1)[0]
            sent = json.loads(document.split("\n", 1)[1])
            self.assertEqual(set(case) - set(sent), set(agent.FIXTURE_ONLY_KEYS), case["eob_id"])

    def test_the_live_run_sends_exactly_these_prompts(self):
        case = CASES[5]
        seen = {}

        def fake_post(payload):
            seen.update(payload)
            raise RuntimeError("stop before the network")

        with mock.patch.object(agent, "_post", side_effect=fake_post):
            with self.assertRaises(RuntimeError):
                pipeline.run_decode(case, "worker+skill")
        expected = pipeline.build_prompts(case, "worker+skill")
        self.assertEqual(seen["model"], expected["model"])
        self.assertEqual(seen["system"], expected["system"])
        self.assertEqual(seen["messages"], [{"role": "user", "content": expected["user"]}])

    def test_skill_pack_does_not_mention_the_evaluation(self):
        skill = agent.load_skill()
        hit = re.search(r"eval|eob_\d|test case|gold|planted", skill, re.IGNORECASE)
        self.assertIsNone(hit, hit and hit.group(0))

    def test_skill_pack_examples_match_no_evaluation_case(self):
        skill = agent.load_skill()
        # Plan figures (deductible, out-of-pocket maximum) and the skill's own
        # escalation threshold are rules, not case details.
        plan_text = (ROOT / "data" / "plan" / "sbc_sunrise.json").read_text(encoding="utf-8")
        allowed = _money(plan_text) | {1000.0}
        skill_amounts = {a for a in _money(skill) - allowed if a >= 100}
        skill_codes = set(re.findall(r"\b\d{5}\b|\b[A-Z]\d{4}\b", skill))
        for case in CASES:
            provider = case["provider"] if isinstance(case["provider"], str) else case["provider"]["name"]
            stem = " ".join(provider.split(" (")[0].split()[:2])
            self.assertFalse(stem in skill, (case["eob_id"], stem))
            for line in case["lines"]:
                self.assertNotIn(line["cpt"], skill_codes, (case["eob_id"], line["cpt"]))
                amounts = {float(line[f]) for f in AMOUNT_FIELDS if line.get(f)}
                self.assertFalse(skill_amounts & amounts, (case["eob_id"], skill_amounts & amounts))
