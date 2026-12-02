# CS 115: what the gradebook says

For the professor. Based on the export of 20 November 2026, 12:00 UTC; all numbers are current grades, not final ones. Every number is built from `grades.csv`, `grade_items.csv` and the gradebook export by `professor_view.py`.

## In short

- 47 students are graded; the class mean is 76.03 and the median 75.93 (range 52.3 to 94.8).
- **12 grades are provisional** because some work is not graded yet (midterm question 9 for 5 students, hw3 for 7). Counting that work as 0 would lower 12 grades, by up to 11.53 points. See the last section.
- Struggling topics: recursion, trees; focus list: recursion, trees, arrays.
- **Answer key to check:** `quiz3_q4` (only 17% chose the key, B; 78% chose C).
- **10 students need help** (grade below 65) and **5 are on the watch list** (grade 65 or above, but weak in several topics); of the watch list, s1046 only because `quiz3_q4` is counted. Whole-class topics, handled separately: recursion, trees.

## Definitions used

- **Evidence:** only graded answers count. A topic needs at least 3 graded questions, otherwise it is "too little evidence" (the course has 40 questions over 9 topics, 4.4 per topic).
- **Struggling topic:** the class scores below 70% on it. In addition the lowest third of topics (3 of 7) are always listed as a focus list, so there is something to act on even if every topic is above the line.
- **Weak in a topic:** the student scores below 60% on it, counting only topics where they have 3 or more graded questions. The suspect `quiz3_q4` is counted as scored; where it decides a place on a list, that is marked.
- **Needs help:** the current grade is below 65. The list always holds at least the lowest 10% of students (5 of 47): if fewer qualify, the lowest grades are added. Missing work is not a separate rule: a missing item is already a 0, so it already lowers the current grade.
- **Watch list:** the grade is 65 or above, but the student is weak in at least 40% of the topics they have evidence on. They are not asked for individual attention in general; you decide topic by topic (see below).
- **Comparable to the needs-help group:** on a topic, a score below 60% (the hard ceiling) and at or below the needs-help group's average on that topic plus 10 points. A watch-list student who is comparable on a topic is suggested for that topic's attention list.
- **Whole-class topic:** the class scores below the struggling line (above). It is handled for the whole class, so it does not get a student-by-student list.

## Topics

Class score on graded answers, split by where the question appeared. Quizzes are all multiple choice; the midterm has multiple-choice (objective) and written questions.

| Topic | Class score | Graded questions | Quizzes | Midterm objective | Midterm written | Status |
|---|---|---|---|---|---|---|
| recursion | 60.3% | 6 | 63.6% | 60.9% | 53.7% | struggling |
| trees | 69.1% | 4 | 51.1% | 78.3% | 74.3% | struggling |
| heaps | 78.3% | 1 | 78.3% | - | - | too little evidence |
| arrays | 78.3% | 4 | 78.4% | 78.3% | - | focus (above the line) |
| stacks and queues | 78.7% | 5 | 76.1% | 80.4% | 80.0% | ok |
| linked lists | 79.5% | 6 | 76.7% | 82.6% | 80.9% | ok |
| hashing | 81.4% | 5 | 81.9% | 80.4% | - | ok |
| big-o | 83.0% | 4 | 83.0% | - | - | ok |
| sorting | | 0 | | | | not assessed yet |

- **trees** is 69.1% counting every graded question and 77.7% without `quiz3_q4`. The question is counted as scored because only you can make the call on the key; if the key is changed, this topic should drop off the list.
- **recursion** has 5 answers not graded yet (midterm question 9). They are not in the score above; once graded the score will be between 58.5% and 61.5%, so it is struggling either way.

Midterm questions: objective 76.8% against written 72.7% overall. Topics with both: linked lists 82.6% objective, 80.9% written; recursion 60.9% objective, 53.7% written; stacks and queues 80.4% objective, 80.0% written; trees 78.3% objective, 74.3% written. Written scores are lower in every one of these topics.

## Does anything in the course look wrong?

1. **`quiz3_q4` answer key.** Of 46 graded answers, 8 chose B (the key), 36 chose C, 1 A and 1 D. It is the only multiple-choice question of 31 where most students picked an answer other than the key. That does not show the key is wrong, but it is worth checking. If C were also accepted, 27 grades would rise (by up to 2.15 points, 1.57 on average) and trees would no longer be flagged. Grades, topic scores and the lists below all count the question as it stands (key B), since the call on the key is yours; please check the key and the question wording.
2. **The midterm skips 3 of 9 topics** (big-o, heaps, sorting), so those are only measured by quizzes. Trees is 8.0% of the quiz points so far but 20% of the midterm, so the topic weighs very differently in the two.
3. **Duplicate rows from regrades.** 6 regrades are in the data; each left both the old and the new answer row in `responses` (6 extra rows, all on the midterm). Adding up every row would double count them; the grades use the newest row. Ignoring the regrades would change 5 grades by 0.6 points.
4. **2 test accounts are enrolled as active students** and have perfect scores on every assignment. They are left out of every grade and average here. Including them would raise the assignment averages: hw1 80.4 to 81.2, hw2 78.2 to 79.1, hw3 80.0 to 81.0.
5. **Late penalty.** It lowers 15 grades (up to 6.0 points); nobody is near the 50% cap.
6. **3 students dropped** in October, after scoring 42 to 44 on hw1 (class average there 80.4). They get no grade and are not in any figure above.
7. **Assignments have no topic data.** Each assignment has one score per student; the 40 questions with topics are all on quizzes and the midterm. Assignments are 40% of the grade, so the topic tables on this page cover only the quiz and midterm part of it and cannot show a weakness that is in the homework. The grades are not affected; the topic and "needs help" views are. Getting the assignment question breakdown would close this gap.

## Students who need help

10 of 47 students (grade below 65; the safety net of 5 was not needed). Lowest grade first. A `*` marks a provisional grade. "Missing" is the number of items not handed in and counted as 0. Weak topics are those below 60% (score in brackets).

| Student | Section | Grade | Why | Weak topics | Missing |
|---|---|---|---|---|---|
| Daniel Liu (s1010) | A | 52.30 | grade 52.30 is below 65 | big-o 50%, linked lists 17%, recursion 33%, trees 29% | 0 |
| Dev Iyer (s1018) | A | 52.90* | grade 52.90 is below 65 | arrays 55%, hashing 15%, recursion 11%, stacks and queues 19%, trees 43% | 0 |
| Ama Silva (s1017) | A | 55.97 | grade 55.97 is below 65 | arrays 18%, hashing 31%, recursion 56%, stacks and queues 50%, trees 50% | 0 |
| Aarav Boateng (s1028) | B | 59.38* | grade 59.38 is below 65 | arrays 36%, big-o 50%, hashing 54%, recursion 54%, stacks and queues 56% | 0 |
| Ravi Adeyemi (s1042) | B | 62.50 | grade 62.50 is below 65 | arrays 45%, recursion 44%, stacks and queues 44%, trees 50% | 0 |
| Sara Ito (s1041) | B | 62.90* | grade 62.90 is below 65 | hashing 31%, recursion 33% | 0 |
| Emma Cohen (s1021) | A | 63.07 | grade 63.07 is below 65 | hashing 31%, linked lists 50%, recursion 28%, stacks and queues 38% | 0 |
| Arjun Reid (s1022) | A | 63.17 | grade 63.17 is below 65 | trees 43% | 1 |
| Layla Vega (s1045) | C | 64.07 | grade 64.07 is below 65 | arrays 55%, linked lists 44%, trees 36% | 0 |
| Kofi Martin (s1038) | B | 64.90 | grade 64.90 is below 65 | stacks and queues 25% | 0 |

## Watch list

5 students have a grade of 65 or more but are weak in at least 40% of their topics. "Suggested topics" are the weak topics where the score is comparable to the needs-help group's (and not a whole-class topic); add the student to that topic's attention list if you agree.

| Student | Section | Grade | Weak topics | Suggested topics | Missing |
|---|---|---|---|---|---|
| Jonah Weiss (s1025) | B | 65.53 | arrays 18%, hashing 31%, linked lists 50% | arrays, hashing, linked lists | 0 |
| Yuki Khan (s1008) | A | 68.33 | big-o 50%, linked lists 33%, trees 50% | big-o, linked lists | 0 |
| Rosa Owusu (s1024) | A | 69.20* | arrays 18%, big-o 50%, recursion 39% | arrays, big-o | 0 |
| Ben Shah (s1046) | C | 73.17 | arrays 36%, recursion 44%, trees 57% (only with `quiz3_q4` counted) | arrays | 0 |
| Maya Sato (s1027) | B | 75.00* | big-o 50%, recursion 46%, stacks and queues 38%, trees 43% | big-o, stacks and queues | 0 |

## Topic by topic

For each topic that is not a whole-class problem: the needs-help students who are weak in it, and the watch-list students comparable to them. "Comparable up to" is the needs-help group's average on the topic plus 10 points, never above 60%.

| Topic | Needs-help group average | Comparable up to | Needs-help students weak here | Watch-list students comparable |
|---|---|---|---|---|
| arrays | 62% | 60% | s1017 (18%), s1028 (36%), s1042 (45%), s1018 (55%), s1045 (55%) | s1024 (18%), s1025 (18%), s1046 (36%) |
| stacks and queues | 52% | 60% | s1018 (19%), s1038 (25%), s1021 (38%), s1042 (44%), s1017 (50%), s1028 (56%) | s1027 (38%) |
| linked lists | 66% | 60% | s1010 (17%), s1045 (44%), s1021 (50%) | s1008 (33%), s1025 (50%) |
| hashing | 58% | 60% | s1018 (15%), s1017 (31%), s1021 (31%), s1041 (31%), s1028 (54%) | s1025 (31%) |
| big-o | 72% | 60% | s1010 (50%), s1028 (50%) | s1008 (50%), s1024 (50%), s1027 (50%) |

- **recursion** is a whole-class topic: the class scores 60.3% and 46% of students are below 60%. A class-level response (review, extra practice) fits better than picking students.
- **trees** is a whole-class topic: the class scores 69.1% and 29% of students are below 60%. A class-level response (review, extra practice) fits better than picking students.

## Work still to be graded

A submission with any ungraded part is left out of the grade, not counted as 0, so these grades are provisional and will move when you grade them.

| Item | Students | Effect |
|---|---|---|
| hw3 | s1013, s1018, s1019, s1024, s1034, s1040, s1041 (7) | the assignment is left out of the assignment score |
| midterm | s1001, s1009, s1012, s1027, s1028 (5) | the whole midterm is left out; their grade is based on quizzes and assignments only, and recursion statistics are missing 5 answers |

If all of this work were counted as 0 instead, 12 grades would fall (by up to 11.53 points) and the class mean would move from 76.03 to 74.42. The syllabus says to leave it out, which is what the grades do.

---

Names and grades appear on this page because it is for the instructor. Scores are points earned over points available.
