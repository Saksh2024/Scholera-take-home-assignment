import duckdb
from pathlib import Path

# ---- Rules from the syllabus (change one of these live in the video) ----
LATE_PCT_PER_DAY = 0.10      # 10% of the item's possible points per day late
LATE_CAP = 0.50              # penalty never exceeds 50% (5 days)
DROP_LOWEST_QUIZ = 1         # how many quizzes to drop
MIN_QUIZZES_TO_DROP = 2      # only drop if the student has at least this many counting quizzes
WEIGHTS = {"quiz": 0.30, "assignment": 0.40, "midterm": 0.30}
EXPORT_TIME = "2026-11-20 12:00:00"

DB_PATH = Path(__file__).parent / "data" / "gradebook.duckdb"
con = duckdb.connect(str(DB_PATH), read_only=True)


def show(title, sql):
    print(f"\n=== {title} ===")
    res = con.execute(sql)
    print([c[0] for c in res.description])
    for row in res.fetchall():
        print(row)


#---- Step 1: latest graded row per student + question ----
con.execute("""CREATE TEMP VIEW current_responses AS 
               SELECT *
               FROM responses
               QUALIFY ROW_NUMBER() OVER (
               PARTITION BY STUDENT_ID,QUESTION_ID
               ORDER BY GRADED_AT DESC
               )= 1
               """)
show("check: row counts", """
    SELECT (SELECT COUNT(*) FROM responses)         AS responses_rows,
           (SELECT COUNT(*) FROM current_responses) AS current_rows
""")

show("check: s1004 midterm", """
    SELECT COUNT(*) AS n_rows, SUM(score) AS total
    FROM current_responses
    WHERE student_id = 's1004' AND question_id LIKE 'midterm%'
""")
# ---- Step 2: item score for quizzes and the midterm ----
con.execute("""
    CREATE TEMP VIEW sitting_items AS
    SELECT
        cr.student_id,
        q.assessment_id,
        SUM(cr.score)                         AS points_earned,
        a.points_possible,
        MIN(cr.submitted_at)                  AS submitted_at,
        COUNT(*)                              AS n_answers,
        COUNT(*) FILTER (WHERE cr.score IS NULL) AS n_ungraded
    FROM current_responses cr
    JOIN questions q ON q.question_id = cr.question_id
    JOIN assessments a ON a.assessment_id = q.assessment_id
    GROUP BY cr.student_id, q.assessment_id, a.points_possible
""")

show("check: s1004 sittings", """
    SELECT * FROM sitting_items WHERE student_id = 's1004' ORDER BY assessment_id
""")

show("check: ungraded sittings", """
    SELECT * FROM sitting_items WHERE n_ungraded > 0
""")

show("check: rows per assessment", """
    SELECT assessment_id, COUNT(*) AS n_students_with_sitting FROM sitting_items GROUP BY assessment_id ORDER BY assessment_id
""")