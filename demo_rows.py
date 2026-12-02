"""Print the actual rows behind the three biggest data problems (for the demo video).

    python demo_rows.py            -> all three
    python demo_rows.py 1          -> only problem 1 (2 = ungraded work, 3 = quiz3_q4)

Read-only: it only reads the gradebook and grades.csv.
"""
import csv
import sys
from pathlib import Path

import duckdb

HERE = Path(__file__).parent
con = duckdb.connect(str(HERE / "data" / "gradebook.duckdb"), read_only=True)
graded = [r["student_id"] for r in csv.DictReader(open(HERE / "grades.csv", newline="", encoding="utf-8"))]
which = sys.argv[1] if len(sys.argv) > 1 else "all"


def show(title, sql, params=()):
    res = con.execute(sql, list(params))
    print(f"\n=== {title} ===")
    print([c[0] for c in res.description])
    for row in res.fetchall():
        print(row)


if which in ("all", "1"):
    show("1. Regrade duplicates: s1004 midterm_q7 appears twice in responses (old row and new row)",
         "SELECT student_id, question_id, answer, score, graded_at FROM responses "
         "WHERE student_id = 's1004' AND question_id = 'midterm_q7' ORDER BY graded_at")
    show("1. The regrades log says the same: 4 became 5",
         "SELECT student_id, question_id, old_score, new_score, regraded_at FROM regrades WHERE student_id = 's1004'")
    show("1. How many (student, question) pairs are duplicated",
         "SELECT COUNT(*) AS n_duplicated_pairs FROM (SELECT student_id, question_id FROM responses "
         "GROUP BY 1, 2 HAVING COUNT(*) > 1)")

if which in ("all", "2"):
    show("2. Ungraded work: s1012 midterm_q9 has submitted_at but no score",
         "SELECT student_id, question_id, submitted_at, score, graded_at FROM responses "
         "WHERE student_id = 's1012' AND question_id = 'midterm_q9'")
    show("2. Ungraded work: hw3 rows with no score (7 students)",
         "SELECT student_id, assessment_id, submitted_at, score, graded_at FROM assignment_submissions "
         "WHERE assessment_id = 'hw3' AND score IS NULL ORDER BY student_id")

if which in ("all", "3"):
    show("3. quiz3_q4: what the 46 graded students answered, against the key",
         "SELECT q.answer_key, r.answer, COUNT(*) AS n_students FROM responses r JOIN questions q USING (question_id) "
         "WHERE r.question_id = 'quiz3_q4' AND r.score IS NOT NULL AND r.student_id IN (SELECT UNNEST(?)) "
         "GROUP BY 1, 2 ORDER BY n_students DESC", [graded])
