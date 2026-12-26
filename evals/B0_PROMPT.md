# B0: plain Claude Code, one fixed prompt

Run once in an empty folder that holds only: `rules.jsonl` with the labels removed, the unit sources, the harness
files and the database login of `VOUCH_RUN`. Vouch's code must not be there. Save the transcript, the time and
the usage in `evals/results/b0/`.

> The folder holds business rules that an AI wrote about old Oracle PL/SQL code (`rules.jsonl`), the code itself
> (`units/`), and files that describe which rows and values may change (`harness/`). You can run the code in the
> Oracle database given in `connection.txt`. Undo every change you make to its tables.
>
> For each of the 60 rules, decide if it is true. A rule is false if any data that the program could meet gives a
> different result, also data that is not in the files, and also if a condition is missing. Write `verdicts.jsonl` with one line per rule: `id`, `verdict` (`true` or
> `false`), `input` that shows it is false or null, and `reason` in one sentence. Judge every rule.
