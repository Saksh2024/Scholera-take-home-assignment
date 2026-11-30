# AI tool log

Things the AI tool got wrong, how I noticed, and the fix.

| # | What the AI did | What was wrong | How I noticed | Fix |
|---|---|---|---|---|
| 2 | Defined `n_real` in the assignment summary query as "active and not a test account". | That wrongly dropped real work from students who later dropped the course: s1100, s1101 and s1102 submitted hw1 before they left, and the definition excluded those rows. | I pointed out that "real" should mean any non-test student for work due before their `dropped_at`, regardless of current status. | `n_real` now means: not a test account, and either still active or the assignment was due before the student's `dropped_at`. Added an `n_dropped_prior` column so the effect is visible. |
| 1 | Wrote a quiz summary query with a `pts_check` column that divided total points by the number of students who answered. | For Quiz 6, nobody has answered yet, so it divided by zero and printed `inf`. | I saw `inf` in the output for Quiz 6 and worked out it was zero responses: Quiz 6 is due 2026-11-27, after the export time of 2026-11-20 12:00 UTC. | Sum the question points directly, and add a `due_at` column and an `upcoming` / `due` status so unsubmitted-but-not-yet-due work is not treated as missing. |
