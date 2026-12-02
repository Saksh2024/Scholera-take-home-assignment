# Data notes

One line per oddity, with the evidence (table, student, row counts) and how it changes the numbers.
These feed REPORT.md and the demo video.

Tags: **[problem]** = something in the export looks wrong. **[rule case]** = correct data the syllabus tells us how to handle.

## Data reference (what each table holds)

Same data in `gradebook.duckdb` and the CSVs. All times UTC. Full text in `data/SCHEMA.md`.

| Table | One row is... | Columns | Notes |
|---|---|---|---|
| students | one account | student_id, name, email | includes 2 test accounts (s9001, s9002) |
| enrollments | one student's enrollment | student_id, course_id, section (A/B/C), status (active/dropped), enrolled_at, dropped_at | 52 rows: 2 test, 47 active, 3 dropped |
| assessments | one quiz, assignment or the midterm | assessment_id, title, category, due_at, points_possible | 11 rows; quizzes 10 pts, midterm 50, assignments 100; quiz6 and hw4 are due after the export |
| questions | one question on a quiz or the midterm | question_id, assessment_id, number, topic, kind (multiple_choice/written), points, answer_key | assignments have NO questions (graded as a whole); question points add up to points_possible for every quiz and the midterm |
| responses | one answer to one question | response_id, student_id, question_id, answer, submitted_at, score, graded_at | 1731 rows; all answers of one sitting share submitted_at; score and graded_at empty until graded; 6 midterm rows are stale regrade duplicates |
| assignment_submissions | one submission of one assignment | submission_id, student_id, assessment_id, submitted_at, score, graded_at | 146 rows, one per student and assignment (hw1 51, hw2 48, hw3 47); score and graded_at empty until graded |
| regrades | one regrade event | regrade_id, student_id, question_id, old_score, new_score, requested_at, regraded_at, reason | log only; the new score is also in responses |

## Assignments (explore.py)

- [rule case] Upcoming: hw4 (due 2026-12-04) is after the export time (2026-11-20 12:00 UTC). 0 submissions. Not missing, must not count as 0. Quiz 6 (due 2026-11-27) is the same.
- [problem] Test accounts s9001 "Test Student" (section A) and s9002 "Sandbox TA" (section B) are enrolled as `active` and submitted hw1, hw2 and hw3. A plain `status = 'active'` filter gives 49 students, not 47. They inflate the averages: hw1 79.0 with them vs 78.1 without, hw2 79.1 vs 78.2, hw3 81.0 vs 80.0. (Basis: every non-test student's graded work, so hw1 includes the 3 dropped students' scores of 42-44. `professor_view.md` and `REPORT.md` use active students only, hence hw1 80.4 vs 81.2 with the test accounts, hw2 78.2 vs 79.1, hw3 80.0 vs 81.0; same effect, different base.)
- [rule case] Missing (due, nothing submitted, 4 total): hw1 s1020, hw2 s1013, hw3 s1005, hw3 s1022. These count as 0.
- [rule case] Ungraded (hw3, 7 rows): s1013, s1018, s1019, s1024, s1034, s1040, s1041. Left out of the grade, not counted as 0. s1034 and s1041 are also late on hw3.
- [rule case] Late (13 submissions by non-test students): hw1 2 (1 day: s1025, 3 days: s1034), hw2 6 (1 day: s1002, s1003, s1004, s1017, s1022; 3 days: s1008), hw3 5 (1 day: s1029, s1031, s1034, s1041; 2 days: s1035). Nobody is more than 3 days late, so the 5-day cap is never reached for assignments.
- [rule case] Dropped students s1100, s1101, s1102 (dropped 12-14 Oct) each submitted hw1 (scores 43, 42, 44, well below the class average of about 79). hw2-hw4 were due after they left, so they are not missing work for them. They get no grade.
- Check: for every assignment, `n_submitted + n_extra + n_test = n_submissions`, and `n_extra` is 0, so there are no unexpected submissions.

## Quizzes

- [rule case] s1004, Quiz 3: submitted 2026-10-13 02:34:47, due 2026-10-09 23:59:00. That is 3 days 2h 35m late, which rounds up to 4 days under the syllabus rule. The raw score is 10/10, so the late penalty (step 2) has to be applied to it. Raw `earned` alone makes this look like a full-marks quiz.
- Lesson for queries: show `points_possible` and days late next to `earned`, otherwise a late full-marks quiz is easy to miss.
- Per-quiz student counts (for example Quiz 1 = 51) are higher than the number of active students because they include dropped students and test accounts.

## Midterm and regrades

- [problem] Duplicate rows in `responses` from regrades: 6 (student, question) pairs appear twice, all on the midterm (s1004 q7, s1011 q9, s1013 q8, s1028 q10, s1036 q8, s1039 q7). The export kept the old row (graded 2026-10-25 23:59) and added a new row (graded 2026-11-03 or 11-04). The `regrades` log matches exactly: old_score and new_score equal the two stored rows for all 6 regrades. A plain `SUM(score)` double-counts the question. Example: s1004's midterm sums to 41 over 11 rows, but the correct total is 37, because the old score of 4 on q7 must be ignored. Rule: per (student, question), keep the row with the latest `graded_at` (syllabus step 1).
- [rule case] Ungraded midterm: `midterm_q9` (written) has no score for s1001, s1009, s1012, s1027, s1028. The whole midterm is excluded for these 5 students until it is graded (syllabus step 4), not counted as 0.
- [problem, to confirm] `quiz3_q4` (trees): the answer key says B, but 40 of 51 students chose C, and only the 9 who chose B got credit (18% correct, versus 60-80% for most questions). The key may be wrong. Do not edit the data; report it and show how grades change if C were accepted.

## Topics: quizzes, midterm objective, midterm subjective (for the professor page)

Method: latest regrade row only, graded answers only, test accounts excluded. Includes dropped students' answers from before they left. Run with `python explore.py quizzes topic`, `midterm topic`, `compare`.

**Structure.** Quizzes: 6 quizzes x 5 multiple-choice questions x 2 points = 60 points. Midterm: 10 questions x 5 points = 50 points, of which 6 objective (multiple choice, 30 points, 60%) and 4 subjective (written, 20 points, 40%).

**Weightage.**
- [finding] The midterm tests only 6 of the 9 topics. Big-O, heaps and sorting have no midterm questions, although they are 13.3%, 10% and 10% of the quiz points.
- [finding] Trees is the lightest quiz topic (2 questions, 4 points, 6.7%, quiz 3 only) but is 20% of the midterm (one objective and one written question). Stacks and queues (quiz 10%, midterm 20%), linked lists and recursion (quiz 13.3%, midterm 20%) are also weighted more on the midterm than on the quizzes.
- [finding] Arrays and hashing have a single midterm question each (5 points, 10%), so each is a thin read on that topic.
- [rule case] Sorting and most of heaps are on quiz 6, which is not due until 2026-11-27, so sorting has no scores yet and heaps has only one scored quiz question.

**Same topic scored differently.**
- [finding] Recursion is the weakest topic everywhere: quizzes 63.6%, midterm 57.5% (objective 60.9%, written 53.7%). The written figure is based on 41 of 46 answers because 5 `midterm_q9` answers are not graded yet, so it can still change.
- [finding] Written questions score below the objective ones on the same topic in all four topics that have both: recursion 53.7 vs 60.9, trees 74.3 vs 78.3, linked lists 80.9 vs 82.6, stacks and queues 80.0 vs 80.4. Overall objective 76.8% vs written 72.7%.
- [problem, tied to the possible wrong key] Trees looks very weak on the quizzes (52.0%) but fine on the midterm (76.3%, a gap of -24.3 points). The quiz figure is only two questions: `quiz3_q5` at 85.7% and `quiz3_q4` at 18.4%, where the key may be wrong (see above). `quiz3_q4` is the only multiple-choice question out of 31 (25 quiz + 6 midterm) where a majority chose a wrong answer. Do not tell the professor that students are weak on trees without this caveat.
- [finding] Linked lists: quizzes 74.0%, midterm 81.7%, and stacks and queues: quizzes 74.1%, midterm 80.2%. Students scored about 6-8 points higher on the midterm than on the quizzes for those topics, while recursion is the only topic with a notable drop on the midterm (57.5% vs 63.6%, 6.1 points lower). Hashing is also lower on the midterm, but only by 1.5 points.
- Hashing (81.9 quiz, 80.4 midterm) and arrays (76.7 quiz, 78.3 midterm) are consistent.
- [problem] Assignments carry no question-level or topic data: `assignment_submissions` holds one score per student and assignment, and the 40 questions with topics are all on quizzes (30) and the midterm (10, of which 4 written). Assignments are 40% of the grade, so every topic figure (class, student, struggling topics, needs-help topic rule) comes from the quiz and midterm part only (the 60% that is not assignments), and cannot show that a student is weak in a topic when the weakness is in homework. Effect on the numbers: none on grades; it limits what the topic pages can say. Example: the 4 students under 60 average 59.6% on assignments, a weakness no topic table can place. Not fixable from this export; the professor would need the assignment question breakdown.

## Naming used in queries (counts are numbers of students)

- `n_total` = all enrollment rows. `n_test` = test accounts (id `s9%`). `n_real` = `n_total - n_test`.
- `n_real_active` = active among real. `n_real_dropped` = dropped among real.
- In the expected-vs-submitted tables, per assessment: `n_real_active`, `n_dropped_after_due` (dropped students who left AFTER the due date; those who left before it are not counted), `n_expected` (= the two added), then `n_real_active_submitted`, `n_dropped_submitted`, `n_test_submitted`, `n_other_submitted` (should be 0), `reconciles`, and `n_missing` (= expected minus real active and dropped submitted; `upcoming` if not due yet).

Population: 52 enrolled = 2 test + 50 real; of the 50 real, 47 active and 3 dropped.

## Decisions I made

- "Real" student: not a test account (`s9%`), and either still active, or the item was due before the student's `dropped_at`. Dropped students' pre-drop work counts as real data; items due after the drop are not missing work for them.
- Quiz drop ties: 18 students have their lowest quiz tied with the next lowest (e.g. s1002 quiz2 and quiz3 both 60%). Every quiz is out of 10 points, so tied quizzes are worth the same points and the choice cannot change a grade. Decision: drop the one due earlier, so the later score is kept, and the result is the same every run.
- Late penalty and the drop interact: s1004's quiz3 is 4 days late (10 becomes 6), but it is the lowest quiz so it is the one dropped. The penalty has no effect on s1004's grade, while the hw2 penalty (64 becomes 54) does.
- Missing quizzes are dropped when they are the lowest: s1012 quiz5, s1026 quiz2, s1033 quiz3, s1039 quiz2 (4 students). Missing one quiz cost them nothing.
- Who is in the numbers: two switches at the top of `grades.py`, both False by default. `INCLUDE_TEST_ACCOUNTS` makes test accounts (s9001, s9002) get a grade and count in class statistics; with it on, 49 students are graded instead of 47 and the mean grade moves from 76.03 to 76.9. `STATS_INCLUDE_DROPPED_STUDENTS` adds dropped students' work to class statistics only (dropped students never get a grade, per the syllabus; their work counts only if due before `dropped_at`). Effect on the hw1 average: 80.4 (graded students only), 81.2 (plus test accounts), 78.1 (plus dropped), 79.0 (everyone).
- Test accounts and dropped students did real submissions: s9001 and s9002 submitted quiz1-5, the midterm and hw1-3, all graded, 100/100 on every assignment, all timestamps 23:59. s1100, s1101, s1102 dropped on 12, 13 and 14 Oct; they have only quiz1-3 work (s1101 has no quiz1) and hw1 (scores 43, 42, 44), nothing after the drop.
- Ungraded work is left out of grades by the syllabus rule (no switch); in statistics it is skipped because its score is empty.
- Ungraded work flag: a grade is provisional when ungraded work was left out (rule 4). `grades.csv` has `needs_check` (true/false) and `ungraded_items` for this; 12 of 47 students are flagged (5 with the midterm: s1001, s1009, s1012, s1027, s1028; 7 with hw3: s1013, s1018, s1019, s1024, s1034, s1040, s1041). The flag is repeated in `explanations.md` (s1012), `student_view.md` (provisional marker and "Waiting to be graded") and `professor_view.md` (pending grading section), because it changes the numbers: counting the pending work as 0 would move 12 grades, by up to 11.5 points.
- Definition, struggling topic: only graded answers; a topic needs at least 3 questions or it is "too little evidence" (heaps has 1 question; sorting has none yet; the course has 40 questions over 9 topics, 4.4 per topic). Struggling = class score below 70% (at 60% no topic qualifies today: recursion is 60.3%). Trees is kept on all graded questions even though its score is low only because of the suspect `quiz3_q4` (77.7% without it). The page also always lists the lowest third of topics (3 of 7), so there is a focus list even when every topic is above the line; today that adds arrays (78.3%).
- Definition, needs help / watch list / topic attention (professor page; every threshold is a named constant at the top of `professor_view.py`, and the minimum number of questions is derived from the data, not typed in): a topic has enough evidence when it has at least ceil(0.5 x average questions per topic) graded questions (average = 40 questions / 9 topics = 4.4, so 3 today); the same rule applies to a student's own questions in a topic. A student is weak in a topic below 60%. **Needs help** = current grade below 65 (10 of 47 today; the lowest-10% safety net, 5 students, is not needed). **Watch list** = grade 65 or above but weak in at least 40% of the topics they have evidence on (5 today). **Topic by topic**: for each topic that is not a whole-class problem, the needs-help students weak in it, plus watch-list students whose score is below 60% (hard ceiling) and at or below the needs-help group's average on that topic plus 10 points (comparable). **Whole-class topic** = the class scores below 70% (recursion 60.3%, trees 69.1%): handled as a class problem, no student-by-student list. `quiz3_q4` is counted as scored (the professor decides on the key); s1046 is on the watch list only because of it and is marked. Earlier versions used grade below 60 or weak on 3 topics (12 students) and then grade below 60 only (4); both were replaced because 12 was too many to follow up and the topic count was hard-coded to this course. A third rule, "missed 50% or more of due assessments", was dropped: missing work is already a 0.

## Still to explore (use data_checks.py)

- [ ] Quizzes: late and missing (data_checks.py lists them; add to notes)
- [ ] Section sizes (section C has 3 students, very small)
