"""Everything about the next live run that can be known without running it.

For each case and arm this builds the exact prompts a live run would send
(the same code path as ``run_decode``), with no API call and no key, and:

* writes their SHA-256 to ``evals/next/prompts.sha256.json``, so a reviewer
  can sign off on a fixed set of prompts and CI fails when they change
  without the file being regenerated,
* estimates the run's tokens and cost, calibrated on the first run: input
  tokens per character for each model, from the recorded usage of the same
  arms on the first ten cases, and the average recorded output per arm,
* gives a ceiling: the cost if every reply hit ``max_tokens``.

Results go to ``evals/next/dry_run.md``.

    python evals/dry_run.py                  # write the manifest and the estimate
    python evals/dry_run.py --check          # CI: fail if either is out of date
    python evals/dry_run.py --show eob_29 worker+skill   # print one prompt pair
    python evals/dry_run.py --verify         # after a live run: were these the prompts sent?
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from clearanswer.agent import ARMS, MAX_TOKENS  # noqa: E402
from clearanswer.pipeline import build_prompts, prompt_sha256  # noqa: E402

FIRST = ROOT / "examples" / "eobs"
NEXT = ROOT / "evals" / "next" / "eobs"
OUTPUTS = ROOT / "examples" / "outputs"
MANIFEST = ROOT / "evals" / "next" / "prompts.sha256.json"
REPORT = ROOT / "evals" / "next" / "dry_run.md"
# $/1M tokens (input, output), the same list prices evals/run_evals.py uses
PRICE = {"claude-haiku-4-5-20251001": (1.0, 5.0), "claude-fable-5": (10.0, 50.0)}


def _cases(folder: Path) -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))]


def _cached(eob_id: str, arm: str) -> dict | None:
    path = OUTPUTS / f"{eob_id}__{arm.replace('+', '_')}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def calibrate() -> dict:
    """Per arm: recorded input tokens per prompt character, and mean output tokens."""
    out = {}
    for arm in ARMS:
        chars = tokens = outs = n = 0
        for eob in _cases(FIRST):
            rec = _cached(eob["eob_id"], arm)
            if not rec or not rec.get("usage"):
                continue
            p = build_prompts(eob, arm)
            chars += len(p["system"]) + len(p["user"])
            tokens += rec["usage"]["input_tokens"]
            outs += rec["usage"]["output_tokens"]
            n += 1
        if not n:
            raise SystemExit(f"no recorded usage for {arm}; cannot calibrate")
        out[arm] = {"tokens_per_char": tokens / chars, "mean_output": outs / n, "cases": n}
    return out


def build() -> tuple[dict, str]:
    cal = calibrate()
    cases = _cases(NEXT)
    manifest: dict[str, dict[str, str]] = {}
    rows, totals = [], {"est": 0.0, "ceiling": 0.0}
    for arm, (model, _) in ARMS.items():
        pin, pout = PRICE[model]
        est_in = est_out = 0.0
        for eob in cases:
            p = build_prompts(eob, arm)
            manifest.setdefault(eob["eob_id"], {})[arm] = prompt_sha256(p["system"], p["user"])
            est_in += (len(p["system"]) + len(p["user"])) * cal[arm]["tokens_per_char"]
            est_out += cal[arm]["mean_output"]
        cost = est_in / 1e6 * pin + est_out / 1e6 * pout
        ceiling = est_in / 1e6 * pin + len(cases) * MAX_TOKENS / 1e6 * pout
        totals["est"] += cost
        totals["ceiling"] += ceiling
        rows.append(
            f"| {arm} | {model} | {est_in:,.0f} | {est_out:,.0f} | ${cost:.2f} | ${ceiling:.2f} |"
        )
    cal_lines = [
        f"| {arm} | {c['tokens_per_char']:.4f} | {c['mean_output']:,.0f} | {c['cases']} |"
        for arm, c in cal.items()
    ]
    md = f"""# Dry run: the next live run, before it runs

Built by `python evals/dry_run.py` with no API call. {len(cases)} cases × {len(ARMS)} arms =
{len(cases) * len(ARMS)} model calls. The exact prompts are hashed in
[`prompts.sha256.json`](prompts.sha256.json); `python evals/dry_run.py --show eob_29 worker+skill`
prints any one of them.

## Estimated cost

| Arm | Model | Input tokens (est.) | Output tokens (est.) | Cost (est.) | At output cap (est.) |
|---|---|---|---|---|---|
{chr(10).join(rows)}
| **All arms** | | | | **${totals['est']:.2f}** | **${totals['ceiling']:.2f}** |

The output-cap estimate assumes every reply runs to the {MAX_TOKENS:,}-token limit, but
input tokens are still estimated, so this is not a guaranteed spending ceiling. Prices are
the list prices in `evals/run_evals.py`; check them before the run.

## How the estimate is made

Input tokens are prompt characters times the input tokens per character that each arm
recorded on the first ten cases. Those recorded prompts also carried the scenario label and
the old skill-pack examples, a small share of each prompt, so the ratio is close but not
exact. Output tokens are each arm's recorded average per case.

| Arm | Input tokens per character | Mean output tokens | Recorded cases |
|---|---|---|---|
{chr(10).join(cal_lines)}

## After the run

Each live output records the hash of the prompts it was sent (`usage.prompt_sha256`).
`python evals/dry_run.py --verify` checks every cached output for these 30 cases against
this manifest and lists missing or mismatched outputs. It returns nonzero until every
expected case/arm is present with its reviewed prompt hash and expected model.
"""
    return manifest, md


def verify(manifest: dict) -> int:
    expected_ids = {eob['eob_id'] for eob in _cases(NEXT)}
    if set(manifest) != expected_ids or any(set(arms) != set(ARMS) for arms in manifest.values()):
        print('manifest is incomplete or has unexpected case/arm entries', file=sys.stderr)
        return 1
    missing, differ, ok = [], [], 0
    for eob_id, arms in sorted(manifest.items()):
        for arm, sha in arms.items():
            rec = _cached(eob_id, arm)
            sent = (rec or {}).get("usage", {}).get("prompt_sha256") if rec else None
            if sent is None:
                missing.append(f"{eob_id} {arm}")
            elif (sent != sha or rec.get('eob_id') != eob_id or rec.get('arm') != arm
                  or rec.get('model') != ARMS[arm][0]):
                differ.append(f"{eob_id} {arm}")
            else:
                ok += 1
    print(f"{ok} outputs were sent the reviewed prompts")
    if differ:
        print(f"{len(differ)} had a prompt or identity mismatch: " + ", ".join(differ))
    if missing:
        print(f"{len(missing)} have no output with a recorded prompt hash yet")
    return 1 if differ or missing else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="fail if the files are out of date")
    ap.add_argument("--verify", action="store_true", help="check a finished run's prompts")
    ap.add_argument("--show", nargs=2, metavar=("EOB_ID", "ARM"), help="print one prompt pair")
    a = ap.parse_args()

    if a.show:
        eob_id, arm = a.show
        path = NEXT / f"{eob_id}.json"
        if not path.exists() or arm not in ARMS:
            print(f"no case {eob_id} or no arm {arm}", file=sys.stderr)
            return 2
        p = build_prompts(json.loads(path.read_text(encoding="utf-8")), arm)
        print(f"MODEL: {p['model']}\n\n=== SYSTEM ===\n{p['system']}\n\n=== USER ===\n{p['user']}")
        return 0

    if a.verify:
        return verify(json.loads(MANIFEST.read_text(encoding="utf-8")))

    manifest, md = build()
    text = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    if a.check:
        stale = [
            p.relative_to(ROOT).as_posix()
            for p, want in ((MANIFEST, text), (REPORT, md))
            if not p.exists() or p.read_text(encoding="utf-8") != want
        ]
        if stale:
            print("out of date: " + ", ".join(stale) + " (run python evals/dry_run.py)")
            return 1
        print("dry run files are up to date")
        return 0
    MANIFEST.write_text(text, encoding="utf-8")
    REPORT.write_text(md, encoding="utf-8")
    print(f"wrote {MANIFEST.relative_to(ROOT)} and {REPORT.relative_to(ROOT)}")
    print(md.split("## How")[0])
    return 0


if __name__ == "__main__":
    sys.exit(main())
