"""The dry run: exact prompts hashed, a cost estimate, and a check that a live run sent them."""

import json
import subprocess
import sys
from pathlib import Path
from unittest import TestCase, mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "evals"))

import dry_run  # noqa: E402

from clearanswer import agent, pipeline  # noqa: E402

MANIFEST = json.loads(dry_run.MANIFEST.read_text(encoding="utf-8"))


class DryRunTests(TestCase):
    def test_committed_files_are_current(self):
        done = subprocess.run([sys.executable, str(ROOT / "evals" / "dry_run.py"), "--check"],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)

    def test_one_hash_per_case_and_arm(self):
        self.assertEqual(len(MANIFEST), 30)
        self.assertTrue(all(set(arms) == set(agent.ARMS) for arms in MANIFEST.values()))
        hashes = [h for arms in MANIFEST.values() for h in arms.values()]
        # the two skill-pack arms send the same prompts to different models
        self.assertEqual(len(set(hashes)), 60)
        self.assertTrue(all(a["worker+skill"] == a["teacher+skill"] for a in MANIFEST.values()))

    def test_changing_the_skill_pack_changes_the_hash(self):
        eob = json.loads((dry_run.NEXT / "eob_29.json").read_text(encoding="utf-8"))
        p = pipeline.build_prompts(eob, "worker+skill")
        self.assertEqual(pipeline.prompt_sha256(p["system"], p["user"]), MANIFEST["eob_29"]["worker+skill"])
        with mock.patch.object(agent, "load_skill", return_value="edited"):
            p2 = pipeline.build_prompts(eob, "worker+skill")
        self.assertNotEqual(pipeline.prompt_sha256(p2["system"], p2["user"]), MANIFEST["eob_29"]["worker+skill"])
        # the arm without the skill pack does not change
        with mock.patch.object(agent, "load_skill", return_value="edited"):
            p3 = pipeline.build_prompts(eob, "worker")
        self.assertEqual(pipeline.prompt_sha256(p3["system"], p3["user"]), MANIFEST["eob_29"]["worker"])

    def test_a_live_run_records_the_hash_and_verify_reads_it(self):
        eob = json.loads((dry_run.NEXT / "eob_29.json").read_text(encoding="utf-8"))
        reply = {"summary": "s", "total_you_owe": None, "actions": [], "escalate": True,
                 "escalate_reason": "r", "lines": []}
        fake = {"usage": {"input_tokens": 10, "output_tokens": 5},
                "content": [{"type": "text", "text": json.dumps(reply)}]}
        with mock.patch.object(agent, "_post", return_value=fake):
            r = pipeline.run_decode(eob, "worker+skill")
        self.assertEqual(r.usage["prompt_sha256"], MANIFEST["eob_29"]["worker+skill"])

        out = Path(self.id().replace(".", "_"))
        tmp = ROOT / ".tmp_dry_run" / out.name
        tmp.mkdir(parents=True, exist_ok=True)
        try:
            (tmp / "eob_29__worker_skill.json").write_text(r.to_json(), encoding="utf-8")
            wrong = json.loads(r.to_json())
            wrong["usage"]["prompt_sha256"] = "0" * 64
            (tmp / "eob_30__worker.json").write_text(json.dumps(wrong), encoding="utf-8")
            with mock.patch.object(dry_run, "OUTPUTS", tmp), mock.patch("builtins.print") as p:
                code = dry_run.verify(MANIFEST)
            said = " ".join(str(c.args[0]) for c in p.call_args_list)
            self.assertEqual(code, 1)
            self.assertIn("1 outputs were sent the reviewed prompts", said)
            self.assertIn("eob_30 worker", said)
        finally:
            for f in tmp.glob("*"):
                f.unlink()
            tmp.rmdir()
            tmp.parent.rmdir()

    def test_missing_or_incomplete_run_never_passes(self):
        with mock.patch.object(dry_run, "_cached", return_value=None):
            self.assertEqual(dry_run.verify(MANIFEST), 1)
        self.assertEqual(dry_run.verify({}), 1)

    def test_hash_is_of_the_prompt_actually_sent(self):
        eob = json.loads((dry_run.NEXT / "eob_29.json").read_text(encoding="utf-8"))
        reply = {"summary": "s", "total_you_owe": None, "actions": [], "escalate": True,
                 "escalate_reason": "r", "lines": []}
        fake = {"usage": {"input_tokens": 10, "output_tokens": 5},
                "content": [{"type": "text", "text": json.dumps(reply)}]}
        with mock.patch.object(agent, "build_system", side_effect=["sent prompt", "later prompt"]), \
                mock.patch.object(agent, "_post", return_value=fake) as send:
            r = pipeline.run_decode(eob, "worker+skill")
        payload = send.call_args.args[0]
        self.assertEqual(r.usage["prompt_sha256"],
                         pipeline.prompt_sha256(payload["system"], payload["messages"][0]["content"]))

    def test_estimate_is_near_the_first_runs_cost_per_case(self):
        text = dry_run.REPORT.read_text(encoding="utf-8")
        total = float(text.split("**All arms** | | | | **$")[1].split("**")[0])
        # the first run cost $1.21 for 10 cases; 30 cases at that rate is about $3.62
        self.assertGreater(total, 2.5)
        self.assertLess(total, 5.0)
