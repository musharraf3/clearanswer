"""The second set of cases: files match the generator, and the math checker's flags match the gold labels."""

import json
import subprocess
import sys
from pathlib import Path
from unittest import TestCase

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clearanswer.agent import build_user_prompt  # noqa: E402
from clearanswer.corpus import chunk_index, load_corpus, load_plan  # noqa: E402
from clearanswer.mathcheck import check_eob  # noqa: E402
from clearanswer.models import LineCategory  # noqa: E402
from clearanswer.pipeline import _line_query  # noqa: E402
from clearanswer.retriever import BM25Index  # noqa: E402

NEXT = ROOT / "evals" / "next"
GOLD = json.loads((NEXT / "gold.json").read_text(encoding="utf-8"))
FIRST = json.loads((ROOT / "evals" / "gold.json").read_text(encoding="utf-8"))
CASES = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((NEXT / "eobs").glob("*.json"))]
CATEGORIES = {c.value for c in LineCategory}


class NextCaseTests(TestCase):
    def test_files_match_the_generator(self):
        done = subprocess.run([sys.executable, str(ROOT / "evals" / "next_cases.py"), "--check"],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_thirty_new_cases_with_their_own_ids(self):
        self.assertEqual(len(CASES), 30)
        ids = {c["eob_id"] for c in CASES}
        self.assertEqual(ids, {k for k in GOLD if not k.startswith("_")})
        self.assertFalse(ids & set(FIRST))
        self.assertTrue(all(c["synthetic"] and "(SYNTHETIC)" in c["member"]["name"] for c in CASES))

    def test_math_flags_match_gold_exactly(self):
        plan = load_plan()
        for c in CASES:
            got = sorted({f.check for f in check_eob(c, plan)})
            self.assertEqual(got, sorted(GOLD[c["eob_id"]]["expected_flags"]), c["eob_id"])

    def test_gold_lines_and_categories_are_valid(self):
        for c in CASES:
            gold = GOLD[c["eob_id"]]
            self.assertEqual(set(gold["lines"]), {line["line_id"] for line in c["lines"]}, c["eob_id"])
            for accept in gold["lines"].values():
                self.assertTrue(set(accept) <= CATEGORIES, accept)
            self.assertTrue(gold["must_mention"])

    def test_every_adjustment_code_is_in_the_corpus(self):
        ids = set(chunk_index(load_corpus()))
        for c in CASES:
            for line in c["lines"]:
                for code in line["codes"] + line["remark_codes"]:
                    self.assertIn(f"CODE-{code}", ids, (c["eob_id"], code))

    def test_each_case_gets_retrieval_and_a_prompt_without_a_model(self):
        chunks = load_corpus()
        index = BM25Index(chunks)
        for c in CASES:
            for line in c["lines"]:
                self.assertTrue(index.search(_line_query(line), k=4), (c["eob_id"], line["line_id"]))
            prompt = build_user_prompt(c, "[]", {})
            document = prompt.split("\n\n", 1)[0].split("\n", 1)[1]
            self.assertEqual(json.loads(document), {key: value for key, value in c.items() if key != "one_liner"})
            self.assertIn("one_liner", c)
