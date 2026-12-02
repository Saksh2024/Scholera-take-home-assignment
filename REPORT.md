# CS 115 gradebook: report

47 students are graded (class mean 76.03). The grades follow the syllabus step by step, and I checked them three ways (section 2). Four problems in the export change numbers; three more limit what the pages can say. Every figure below comes from `grades.csv`, `grade_items.csv`, `sensitivity.csv` or the pages built from them.

## 1. Data problems and how they change the numbers

| # | Problem | Effect on the numbers |
|---|---|---|
| 1 | **6 duplicated midterm rows from regrades** (s1004 q7, s1011 q9, s1013 q8, s1028 q10, s1036 q8, s1039 q7): the export keeps the old row and adds the new one. | A plain SUM counts them twice: s1004's midterm would be 41 instead of 37. I use the latest row per student and question. Ignoring the regrades would change 5 grades by 0.6. |
| 2 | **Ungraded work**: midterm q9 (5 students), hw3 (7 students). | The syllabus leaves a partly graded item out, so 12 grades are provisional and flagged (`needs_check`). Counting the work as 0 would lower 12 grades by up to 11.53 and the mean from 76.03 to 74.42. |
| 3 | **`quiz3_q4` answer key probably wrong**: 8 of 46 students chose the key (B), 36 chose C; the only one of 31 multiple-choice questions where most students picked a wrong answer. | Counted as it stands (the professor decides). If C were also accepted, 27 grades would rise by up to 2.15 and the mean would go to 76.93. Dropping the question would move trees from 69.1% to 77.7% and s1046 off the watch list. |
| 4 | **2 test accounts** (s9001, s9002) are enrolled as active and submitted everything with perfect assignment scores. | A plain `active` filter gives 49 students, not 47. They are excluded; including them would lift the mean to 76.9 and the hw averages (hw1 80.4 to 81.2, hw2 78.2 to 79.1, hw3 80.0 to 81.0). |
| 5 | **3 students dropped in October** (s1100 to s1102) after hw1 scores of 42 to 44. | No grade and not in any statistic. Their work after dropping is not counted as missing. |
| 6 | **Assignments have no question or topic data** (one score each). | No effect on grades. Assignments are 40% of the grade, so every topic view covers only the quiz and midterm part, and cannot show a weakness in homework. |
| 7 | **The midterm covers 6 of 9 topics**; trees is 20% of the midterm but 8% of the quiz points so far. | Topic comparisons are uneven: heaps rests on 1 question and sorting has none yet (quiz 6 is not due). |

Not problems, but rules the data forces: hw4 and quiz 6 are due after the export, so they are upcoming, not 0; 4 missing items count as 0; late penalties apply to quizzes as well (s1004's quiz 3 was 4 days late; with the penalty off, 15 grades would move by up to 6.00).

## 2. How I checked the grades

- **By hand first.** I calculated s1004, s1007 and s1012 on paper before comparing. s1004 (73.27) and s1007 (87.27) matched. My s1012 came out 69.20: I counted the ungraded q9 as 0 and dropped the wrong quiz. The correct figure is 72.71 (midterm left out, the missing quiz 5 is the dropped one, weights 3/7 and 4/7).
- **`checks.py`: 28 checks, all pass.** An independent plain-Python recalculation matches all 47 grades; synthetic cases cover an ungraded quiz; four sensitivity runs show how many grades move per rule.
- **Checks inside `grades.py`.** Every step prints row counts and a duplicate check (silent when clean).
- **Nothing typed in by hand.** The student page, professor page and reply are generated from the tables.

## 3. What I decided, and what I left out

- **No UI, no edits to the data, no predicted grades.** Anything wrong is reported, not fixed. I did not change the `quiz3_q4` key.
- **Syllabus rules where it was silent on ties:** the earlier-due quiz is dropped on a tie (same points, no grade changes).
- **Definitions I chose** (constants at the top of `professor_view.py`, written on the page): a topic needs about half the average questions per topic (3 here); needs help = grade below 65 (10 students); watch list = grade 65 or more but below 60% in at least 40% of topics (5); comparable = at or below the needs-help group's topic average plus 10 points; whole-class topic = class below 70% (recursion, trees), handled for the class. A fixed "grade below 60 or weak on 3 topics" gave 12 students, more than one professor can follow up.
- **Public ranking.** The professor wanted named grades on the course page. The reply gives section averages and two top 10 lists by ID (with and without provisional grades), asks them to settle the ungraded work and the `quiz3_q4` key first, and asks them to reconsider naming students (consent, FERPA).
- **Left out of the student page:** other students' names or grades, and any predicted grade. Only s1018 has a page.
- **Not done:** an assignment topic breakdown (the data does not exist); deriving the student page's "at least 8 points" rule from the data (still typed in); a section C analysis (3 students).

## 4. Where the AI tool went wrong

`AI_LOG.md` has 8 entries with how each was noticed. The sharpest: it decided on its own to leave `quiz3_q4` out of students' topic scores. Whether a key is wrong is the professor's decision, so both pages now count it and flag it.
