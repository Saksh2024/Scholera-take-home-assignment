# Data notes

One line per oddity, with the evidence (table, student, row counts) and how it changes the numbers.
These feed REPORT.md and the demo video.

Tags: **[problem]** = something in the export looks wrong. **[rule case]** = correct data the syllabus tells us how to handle.

## Assignments (explore.py)

- [rule case] Upcoming: hw4 (due 2026-12-04) is after the export time (2026-11-20 12:00 UTC). 0 submissions. Not missing, must not count as 0. Quiz 6 (due 2026-11-27) is the same.
- [problem] Test accounts s9001 "Test Student" (section A) and s9002 "Sandbox TA" (section B) are enrolled as `active` and submitted hw1, hw2 and hw3. A plain `status = 'active'` filter gives 49 students, not 47. They inflate the averages: hw1 79.0 with them vs 78.1 without, hw2 79.1 vs 78.2, hw3 81.0 vs 80.0.
- [rule case] Missing (due, nothing submitted, 4 total): hw1 s1020, hw2 s1013, hw3 s1005, hw3 s1022. These count as 0.
- [rule case] Ungraded (hw3, 7 rows): s1013, s1018, s1019, s1024, s1034, s1040, s1041. Left out of the grade, not counted as 0. s1034 and s1041 are also late on hw3.
- [rule case] Late (13 submissions by non-test students): hw1 2 (1 day: s1025, 3 days: s1034), hw2 6 (1 day: s1002, s1003, s1004, s1017, s1022; 3 days: s1008), hw3 5 (1 day: s1029, s1031, s1034, s1041; 2 days: s1035). Nobody is more than 3 days late, so the 5-day cap is never reached for assignments.
- [rule case] Dropped students s1100, s1101, s1102 (dropped 12-14 Oct) each submitted hw1 (scores 43, 42, 44, well below the class average of about 79). hw2-hw4 were due after they left, so they are not missing work for them. They get no grade.
- Check: for every assignment, `n_submitted + n_extra + n_test = n_submissions`, and `n_extra` is 0, so there are no unexpected submissions.

## Quizzes

- [rule case] s1004, Quiz 3: submitted 2026-10-13 02:34:47, due 2026-10-09 23:59:00. That is 3 days 2h 35m late, which rounds up to 4 days under the syllabus rule. The raw score is 10/10, so the late penalty (step 2) has to be applied to it. Raw `earned` alone makes this look like a full-marks quiz.
- Lesson for queries: show `points_possible` and days late next to `earned`, otherwise a late full-marks quiz is easy to miss.
- Per-quiz student counts (for example Quiz 1 = 51) are higher than the number of active students because they include dropped students and test accounts.

## Decisions I made

- "Real" student: not a test account (`s9%`), and either still active, or the item was due before the student's `dropped_at`. Dropped students' pre-drop work counts as real data; items due after the drop are not missing work for them.

## Still to explore (use data_checks.py)

- [ ] Quizzes: ungraded, late, missing (data_checks.py lists them)
- [ ] Midterm: duplicated rows from regrades, ungraded written answers
- [ ] Multiple-choice answer keys that look wrong
- [ ] Section sizes (section C is very small)
