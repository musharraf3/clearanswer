# Dry run: the next live run, before it runs

Built by `python evals/dry_run.py` with no API call. 30 cases × 3 arms =
90 model calls. The exact prompts are hashed in
[`prompts.sha256.json`](prompts.sha256.json); `python evals/dry_run.py --show eob_29 worker+skill`
prints any one of them.

## Estimated cost

| Arm | Model | Input tokens (est.) | Output tokens (est.) | Cost (est.) | At output cap (est.) |
|---|---|---|---|---|---|
| worker | claude-haiku-4-5-20251001 | 40,667 | 22,311 | $0.15 | $0.57 |
| worker+skill | claude-haiku-4-5-20251001 | 83,689 | 24,477 | $0.21 | $0.61 |
| teacher+skill | claude-fable-5 | 109,005 | 41,769 | $3.18 | $6.34 |
| **All arms** | | | | **$3.54** | **$7.51** |

The output-cap estimate assumes every reply runs to the 3,500-token limit, but
input tokens are still estimated, so this is not a guaranteed spending ceiling. Prices are
the list prices in `evals/run_evals.py`; check them before the run.

## How the estimate is made

Input tokens are prompt characters times the input tokens per character that each arm
recorded on the first ten cases. Those recorded prompts also carried the scenario label and
the old skill-pack examples, a small share of each prompt, so the ratio is close but not
exact. Output tokens are each arm's recorded average per case.

| Arm | Input tokens per character | Mean output tokens | Recorded cases |
|---|---|---|---|
| worker | 0.3332 | 744 | 10 |
| worker+skill | 0.3036 | 816 | 10 |
| teacher+skill | 0.3955 | 1,392 | 10 |

## After the run

Each live output records the hash of the prompts it was sent (`usage.prompt_sha256`).
`python evals/dry_run.py --verify` checks every cached output for these 30 cases against
this manifest and lists missing or mismatched outputs. It returns nonzero until every
expected case/arm is present with its reviewed prompt hash and expected model.
