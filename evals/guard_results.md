# Quote guard: old fuzzy match vs. strict check (ClearAnswer)

Real quotes from the recorded model outputs in examples/outputs: 98.

| Quotes | Old guard accepts | Strict check accepts |
|---|---|---|
| Real, as the model wrote them | 98 | 98 |
| Tampered: changed number (82) | 78 | 0 |
| Tampered: dropped negation (45) | 41 | 0 |
| Tampered: added negation (79) | 75 | 0 |
| Tampered: swapped word (77) | 71 | 0 |

Each tampered quote is a real quote with one edit that changes its meaning.
A tampered quote the guard accepts would be shown to a reader as verified.

Reasons the strict check gave: changes_negation 142, changes_number 82, changes_wording 59
