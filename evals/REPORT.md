# Eval report

Written by `evals/run_versions.py` from the files in `evals/results/`.

**Labels by:** developer, not an SQL expert. An AI helped to word the notes. Two were corrected later: see `evals/FAILURES.md`.

- **V1** Listed values and random mixes: postgres, 2026-12-31
- **V2** Boundaries, code constants, shrinking: postgres, 2026-12-31
- **V1 on Oracle** Listed values and random mixes: oracle, 2026-12-31
- **V2 on Oracle** Boundaries, code constants, shrinking: oracle, 2026-12-31

## Natural rules: 31

| | V1 | V2 | V1 on Oracle | V2 on Oracle |
|---|---|---|---|---|
| False rules caught (recall) | 1 of 7 (14%) | 2 of 7 (29%) | 1 of 7 (14%) | 2 of 7 (29%) |
| Right when it says wrong (precision) | 1 of 1 (100%) | 2 of 2 (100%) | 1 of 1 (100%) | 2 of 2 (100%) |
| False rules called supported | 0 | 0 | 0 | 0 |
| Missed, but a gap was named | 5 of 6 (83%) | 4 of 5 (80%) | 5 of 6 (83%) | 5 of 5 (100%) |
| False alarms | 0 of 24 (0%) | 0 of 24 (0%) | 0 of 24 (0%) | 0 of 24 (0%) |
| Can't test | 2 of 31 (6%) | 2 of 31 (6%) | 0 of 31 (0%) | 0 of 31 (0%) |
| Weak | 5 of 31 (16%) | 0 of 31 (0%) | 5 of 31 (16%) | 0 of 31 (0%) |
| Median inputs to find a break | 262 | 151.0 | 262 | 151.0 |
| Seconds per rule | 0.134 | 3.534 | 0.151 | 6.868 |
| AI cost per rule | $0.000000 | $0.000000 | $0.000000 | $0.000000 |

## Plugin rules: 19

| | V1 | V2 | V1 on Oracle | V2 on Oracle |
|---|---|---|---|---|
| False rules caught (recall) | 8 of 15 (53%) | 11 of 15 (73%) | 8 of 15 (53%) | 11 of 15 (73%) |
| Right when it says wrong (precision) | 8 of 8 (100%) | 11 of 11 (100%) | 8 of 8 (100%) | 11 of 11 (100%) |
| False rules called supported | 0 | 0 | 0 | 0 |
| Missed, but a gap was named | 5 of 7 (71%) | 3 of 4 (75%) | 4 of 7 (57%) | 4 of 4 (100%) |
| False alarms | 0 of 4 (0%) | 0 of 4 (0%) | 0 of 4 (0%) | 0 of 4 (0%) |
| Can't test | 1 of 19 (5%) | 1 of 19 (5%) | 0 of 19 (0%) | 0 of 19 (0%) |
| Weak | 5 of 19 (26%) | 1 of 19 (5%) | 5 of 19 (26%) | 1 of 19 (5%) |
| Median inputs to find a break | 31.0 | 152 | 31.0 | 152 |
| Seconds per rule | 0.058 | 1.413 | 0.05 | 2.725 |
| AI cost per rule | $0.000000 | $0.000000 | $0.000000 | $0.000000 |

Every miss and false alarm is explained in `evals/FAILURES.md`.
