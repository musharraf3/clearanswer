# Quote guard: old fuzzy match vs. strict check (ClearAnswer)

Real quotes from the recorded model outputs in examples/outputs: 98.

| Quotes | Old guard accepts | Strict check accepts |
|---|---|---|
| Real, as the model wrote them | 98 | 98 |
| Tampered: changed number (82) | 78 | 0 |
| Tampered: dropped negation (45) | 41 | 0 |
| Tampered: added negation (79) | 75 | 0 |
| Tampered: swapped word (77) | 71 | 0 |
| Tampered: flipped sign (12) | 8 | 0 |
| Tampered: added comparison (12) | 8 | 0 |
| Tampered: un-/in- antonym (39) | 35 | 0 |
| Tampered: cut off a negation (16) | 16 | 0 |
| Tampered: signed amount (11) | 7 | 0 |
| Tampered: added math symbol (5) | 1 | 0 |
| Tampered: negation further back (4) | 4 | 0 |
| Tampered: joined two sentences (97) | 97 | 0 |

Each tampered quote is a real quote with one edit that changes its meaning,
or a passage lifted from the source in a way that changes it: from after a
negation, across a sentence break with the break dropped, or around a
range, fraction or date with its separator dropped.
A tampered quote the guard accepts would be shown to a reader as verified.

Reasons the strict check gave: changes_negation 142, changes_number 105, changes_wording 98, crosses_sentence 97, cuts_off_negation 20, changes_operator 17
