# ClearAnswer eval results

Scored 2026-12-22 · 10 synthetic EOB cases · all numbers from REAL API runs
(cached in `examples/outputs/`; math-flag detection is deterministic code and identical across arms).

**Before you use these numbers:** the recorded runs for these ten cases sent each case's
scenario label to the model (on four it named the planted error), and the skill pack's
examples carried the details of eob_02, eob_03 and eob_05. The accuracy, must-mention and
escalation columns are not evidence about either model or the skill pack; the cost column
stands. Both leaks are closed and checked by `tests/test_prompt_leaks.py`. See the README.

| Arm | Model | Line category acc. | Extra rows | Must-mention coverage | Citation groundedness | Escalation acc. | FK grade | Total cost |
|---|---|---|---|---|---|---|---|---|
| worker | claude-haiku-4-5-20251001 | 13/14 (93%) | 2 | 21/26 (81%) | 29/29 (100%) | 10/10 | 8.0 | $0.0527 |
| worker+skill | claude-haiku-4-5-20251001 | 14/14 (100%) | 0 | 22/26 (85%) | 32/32 (100%) | 10/10 | 7.8 | $0.0704 |
| teacher+skill | claude-fable-5 | 14/14 (100%) | 0 | 20/26 (77%) | 37/37 (100%) | 9/10 | 8.0 | $1.0823 |

**Line category accuracy** is counted per gold-labeled line: a line is correct only when
the model returns exactly one row for it with an accepted category. **Extra rows** counts
rows beyond that: repeats of a gold line, and rows for lines with no gold label.

**Reading the table:** "worker" is Haiku 4.5 alone; "worker+skill" adds the skill pack
authored by Claude Fable 5 (`skills/eob-decoding.md`); "teacher+skill" is Fable 5 itself,
as the quality ceiling. The product bet: worker+skill ≈ teacher quality at ~10x lower cost.
Prices: Haiku 4.5 $1/$5 per 1M tokens; Fable 5 $10/$50 per 1M tokens (list, July 2026).
