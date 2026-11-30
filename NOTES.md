# Data notes

One line per oddity, with the evidence (table, student, row counts) and how it changes the numbers.
These feed REPORT.md and the demo video.

## Confirmed so far

- Quiz 6 (due 2026-11-27) and Assignment 4 (due 2026-12-04) are after the export time (2026-11-20 12:00 UTC). They are upcoming, not missing, and must not count as 0.
- Per-quiz student counts (for example Quiz 1 = 51) are higher than the number of active students, so they include dropped students (and possibly test accounts). Class-wide queries need an explicit rule for who is included.

- [rule case] s1004, Quiz 3: submitted 2026-10-13 02:34:47, due 2026-10-09 23:59:00. That is 3 days 2h 35m late, which rounds up to 4 days late under the syllabus rule. The raw score is 10/10, so the late penalty (step 2) has to be applied to it. Raw `earned` alone makes this look like a full-marks quiz.
- Lesson for queries: show `points_possible` and the lateness (days late) next to `earned`. The first version of the s1004 quiz query had only `earned`, `submitted_at` and `due_at`, so the late submission was easy to miss. Add `points_possible` and `days_late` columns.

## To check

- [ ] Duplicate rows in `responses` for the same student and question (regrades?)
- [ ] Ungraded rows: `responses.score IS NULL` and `assignment_submissions.score IS NULL`
- [ ] Late quizzes, midterm and assignments, and how many days late
- [ ] Active students with nothing submitted for work already due
- [ ] Dropped students: what they submitted vs. their `dropped_at` date
- [ ] Test or sandbox accounts in `students` / `enrollments`
- [ ] Multiple-choice questions where most students chose a different answer than `answer_key`
- [ ] Section sizes (section C is very small)

## Decisions I made

(Write each decision here with the reason, so it can go into REPORT.md.)

- "Real" student definition: not a test account (`s9%`), and either still active, or the item was due before the student's `dropped_at`. Dropped students' pre-drop work counts as real data; items due after the drop are not missing work for them. All three dropped students (s1100-s1102) left after hw1 was due and before hw2 was due.
