# Eval report

Written by `evals/run_versions.py` from the files in `evals/results/`.

**Labels by:** developer, not an SQL expert. An AI helped to word the notes. At least one label looks wrong: see `evals/FAILURES.md`.

- **V1** Listed values and random mixes: postgres, 2026-12-29
- **V2** Boundaries, code constants, shrinking: postgres, 2026-12-29

## Natural rules: 21

| | V1 | V2 |
|---|---|---|
| False rules caught (recall) | 1 of 5 (20%) | 2 of 5 (40%) |
| Right when it says wrong (precision) | 1 of 3 (33%) | 2 of 4 (50%) |
| False rules called supported | 0 | 0 |
| Missed, but a gap was named | 2 of 4 (50%) | 2 of 3 (67%) |
| False alarms | 2 of 16 (12%) | 2 of 16 (12%) |
| Can't test | 2 of 21 (10%) | 2 of 21 (10%) |
| Weak | 3 of 21 (14%) | 0 of 21 (0%) |
| Median inputs to find a break | 48 | 112.0 |
| Seconds per rule | 0.222 | 0.464 |
| AI cost per rule | $0.000000 | $0.000000 |

## Plugin rules: 19

| | V1 | V2 |
|---|---|---|
| False rules caught (recall) | 6 of 13 (46%) | 8 of 13 (62%) |
| Right when it says wrong (precision) | 6 of 7 (86%) | 8 of 9 (89%) |
| False rules called supported | 0 | 0 |
| Missed, but a gap was named | 2 of 7 (29%) | 4 of 5 (80%) |
| False alarms | 1 of 6 (17%) | 1 of 6 (17%) |
| Can't test | 1 of 19 (5%) | 1 of 19 (5%) |
| Weak | 6 of 19 (32%) | 1 of 19 (5%) |
| Median inputs to find a break | 29.5 | 151.0 |
| Seconds per rule | 0.089 | 0.384 |
| AI cost per rule | $0.000000 | $0.000000 |

Every miss and false alarm is explained in `evals/FAILURES.md`.
