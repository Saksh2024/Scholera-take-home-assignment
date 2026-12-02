# CS 115 gradebook: report

## 1. The data, and who I counted as a student

The export has 7 tables: 52 students and 52 enrollments (49 active, 3 dropped), 11 assessments (6 quizzes, 4 assignments, the midterm), 40 questions (36 multiple choice, 4 written), 1,731 responses, 146 assignment submissions and 6 regrades. Grades are calculated as of the export time, 20 November 2026, 12:00 UTC; quiz 6 and hw4 are not due yet.

- **Test accounts.** Two of the 49 active enrollments are test accounts (s9001, s9002). I treated the other 47 as the real students; these are the only ones who get a grade.
- **Dropped students.** Three students (s1100 to s1102) dropped on 12 to 14 October, after handing in quizzes 1 to 3 and hw1 (scores of 42 to 44). They get no final grade, as the syllabus says, and I leave them out of every average and topic statistic on the pages. A switch in the code can add their work due before they dropped, but it is off.
- **Result.** 47 graded students, class mean 76.03. 12 of the 47 grades are provisional because some of their work is not graded yet (section 3, problem 2). I flag them everywhere instead of presenting them as final.

## 2. What I decided

- **Grades follow the syllabus, in its order.** Latest regrade per answer; late penalty on quizzes and assignments; a missing item is 0; a submission with any ungraded part is left out of the grade (not 0) and flagged; not-yet-due work (quiz 6, hw4) is not counted; lowest quiz dropped only if at least 2 count. The syllabus is silent on ties for the dropped quiz: I drop the earlier-due one (same points, so no grade changes).
- **I flag, I do not judge.** I found that `quiz3_q4` may deserve a check (section 3, problem 3), but the data cannot tell me whether the key is wrong. So every grade and topic figure counts the question exactly as the key says, and I report the doubt to the professor with the effect of the alternative.
- **I did not edit the data.** Anything that looks wrong is reported here, not fixed. No UI, no predicted grades.
- **Definitions I chose** (constants at the top of `professor_view.py`, written on the page): needs help = grade below 65 (10 students); watch list = grade 65 or more but below 60% in at least 40% of topics (5), suggested for a topic when they score at or below the needs-help group's average there plus 10 points (never above 60%); whole-class topic = class below 70% (recursion, trees), handled for the class, not student by student. A topic needs about half the average questions per topic (3 here). An earlier rule gave 12 students, more than one professor can follow up.

## 3. Data problems and how they change the numbers

| # | Problem | Effect on the numbers |
|---|---|---|
| 1 | **6 duplicated midterm rows from regrades** (s1004 q7, s1011 q9, s1013 q8, s1028 q10, s1036 q8, s1039 q7): the export keeps the old row and adds the new one. | A plain SUM counts them twice: s1004's midterm would be 41 instead of 37. I use the latest row per student and question. Ignoring the regrades would change 5 grades by 0.6. |
| 2 | **Ungraded work**: midterm q9 (5 students), hw3 (7 students). | Left out per the syllabus, so 12 grades are provisional (`needs_check`). Counting the work as 0 would lower 12 grades by up to 11.53 and the mean from 76.03 to 74.42. |
| 3 | **`quiz3_q4`: a key worth checking** (a flag, not a finding that it is wrong). 8 of 46 students chose the key (B) and 36 chose C; it is the only one of 31 multiple-choice questions where most students chose something other than the key. | Counted as the key says. If C were also accepted, 27 grades would rise by up to 2.15 and the mean would go to 76.93. If the question were dropped, trees would move from 69.1% to 77.7% and s1046 would leave the watch list. The professor needs to decide. |
| 4 | **2 test accounts** (s9001, s9002) enrolled as active, with perfect assignment scores. | A plain `active` filter gives 49 students, not 47. Including them would lift the mean to 76.9 and the hw averages (hw1 80.4 to 81.2, hw2 78.2 to 79.1, hw3 80.0 to 81.0). |
| 5 | **Assignments have no question or topic data** (one score each). | No effect on grades. Assignments are 40% of the grade, so every topic view covers only the quiz and midterm part and cannot show a weakness in homework. |
| 6 | **The midterm covers 6 of 9 topics**; trees is 20% of the midterm but 8% of the quiz points so far. | Topic comparisons are uneven: heaps rests on 1 question and sorting has none yet (quiz 6 is not due). |

Not problems, but cases the data forces me to handle: 4 missing items count as 0; late penalties apply to quizzes too (s1004's quiz 3 was 4 days late; with the penalty off, 15 grades would move by up to 6.00).

## 4. How I checked the grades

- **By hand first.** I calculated s1004, s1007 and s1012 on paper before comparing. s1004 (73.27) and s1007 (87.27) matched. My s1012 came out 69.20 (I counted the ungraded q9 as 0 and dropped the wrong quiz); the correct figure is 72.71.
- **`checks.py`: 28 checks, all pass,** including an independent plain-Python recalculation of all 47 grades, synthetic ungraded-quiz cases and four sensitivity runs.
- **Inside `grades.py`,** every step prints row counts and a duplicate check (silent when clean). The pages and the reply are generated from the tables, not typed.

## 5. What I left out

- **Named public ranking.** My reply gives section averages and two top 10 lists by ID (with and without provisional grades), asks the professor to settle the ungraded work and the `quiz3_q4` key first, and to reconsider naming students (consent, FERPA).
- **Student page:** other students' names or grades, and any predicted grade. Only s1018 has a page.
- **Not done:** an assignment topic breakdown (the data does not exist); deriving the student page's "at least 8 points" rule from the data (still typed in); any analysis of section C (3 students).

I also kept a log of mistakes my AI tool made and how I caught them in `AI_LOG.md`.
