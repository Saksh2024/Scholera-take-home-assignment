import sys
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

# Run a subset of checks by passing keywords: a check prints only if its title contains ALL of them.
#   python grades.py                -> everything
#   python grades.py duplicate      -> only the duplicate checks
FILTER = [a.lower() for a in sys.argv[1:]]


def show(title, sql):
    if FILTER and not all(f in title.lower() for f in FILTER):
        return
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

show("check: duplicate student+question rows in current_responses (expect none)", """
    SELECT student_id, question_id, COUNT(*) AS n_rows
    FROM current_responses
    GROUP BY student_id, question_id
    HAVING COUNT(*) > 1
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

show("check: duplicate student+assessment rows in sitting_items (expect none)", """
    SELECT student_id, assessment_id, COUNT(*) AS n_rows
    FROM sitting_items
    GROUP BY student_id, assessment_id
    HAVING COUNT(*) > 1
""")

show("check: assessments whose question points do not add up to points_possible (expect none)", """
    SELECT a.assessment_id, a.points_possible, SUM(q.points) AS sum_question_points
    FROM assessments a
    JOIN questions q ON q.assessment_id = a.assessment_id
    GROUP BY a.assessment_id, a.points_possible
    HAVING SUM(q.points) <> a.points_possible
""")
# ---- Step 3: item score for assignments ----
# assignment_submissions: one row per student per assignment (hw1-hw3), score empty until graded.
# assessments: gives points_possible (100). Assignments have no questions.
con.execute("""
    CREATE TEMP VIEW assignment_items AS
    SELECT
        s.student_id,
        s.assessment_id,
        s.score AS points_earned,
        a.points_possible,
        s.submitted_at,
        1 AS n_answers,
        CASE WHEN s.score IS NULL THEN 1 ELSE 0 END AS n_ungraded
    FROM assignment_submissions s
    JOIN assessments a ON a.assessment_id = s.assessment_id
""")
show("check: duplicate assignment submissions (expect none)", """
    SELECT student_id, assessment_id, COUNT(*) AS n_rows
    FROM assignment_submissions
    GROUP BY student_id, assessment_id
    HAVING COUNT(*) > 1
""")

show("check: s1004 assignments", """
    SELECT * FROM assignment_items WHERE student_id = 's1004' ORDER BY assessment_id
""")

show("check: ungraded assignments", """
    SELECT * FROM assignment_items WHERE n_ungraded > 0 ORDER BY student_id
""")

show("check: assignments rows per assessment", """
    SELECT assessment_id, COUNT(*) AS n_students_with_submission
    FROM assignment_items GROUP BY assessment_id ORDER BY assessment_id
""")


# ---- Step 4: one row per in-scope student x assessment, with a status ----
# enrollments: one row per student (status active/dropped). assessments: 11 rows with due_at.
# sitting_items + assignment_items: only the items a student actually submitted.

# Who gets a grade: active and not a test account (s9...). Dropped students get no grade.
con.execute("""
    CREATE TEMP VIEW in_scope_students AS
    SELECT student_id
    FROM enrollments
    WHERE status = 'active' AND student_id NOT LIKE 's9%'
""")

# Everything that was submitted, quizzes + midterm + assignments, same columns.
con.execute("""
    CREATE TEMP VIEW all_items AS
    SELECT * FROM sitting_items
    UNION ALL
    SELECT * FROM assignment_items
""")

# Every student x every assessment, with what happened to it as of the export time.
con.execute(f"""
    CREATE TEMP VIEW item_status AS
    SELECT
        s.student_id,
        a.assessment_id,
        a.category,
        a.due_at,
        i.points_earned,
        a.points_possible,
        i.submitted_at,
        CASE
            WHEN i.student_id IS NOT NULL AND i.n_ungraded > 0 THEN 'excluded_ungraded'
            WHEN i.student_id IS NOT NULL                      THEN 'counted'
            WHEN a.due_at <= TIMESTAMP '{EXPORT_TIME}'         THEN 'missing_zero'
            ELSE 'upcoming'
        END AS status
    FROM in_scope_students s
    CROSS JOIN assessments a
    LEFT JOIN all_items i
        ON i.student_id = s.student_id AND i.assessment_id = a.assessment_id
""")

show("check: in-scope students (expect 47)", """
    SELECT COUNT(*) AS n_in_scope_students FROM in_scope_students
""")

show("check: item status counts (expect counted 402, excluded_ungraded 12, missing_zero 9, upcoming 94)", """
    SELECT status, COUNT(*) AS n_items FROM item_status GROUP BY status ORDER BY status
""")

show("check: missing work (expect 9)", """
    SELECT student_id, assessment_id, due_at FROM item_status
    WHERE status = 'missing_zero' ORDER BY assessment_id, student_id
""")

show("check: duplicate student+assessment rows in item_status (expect none)", """
    SELECT student_id, assessment_id, COUNT(*) AS n_rows
    FROM item_status GROUP BY student_id, assessment_id HAVING COUNT(*) > 1
""")

show("check: submitted items from students outside the grade population (info only)", """
    SELECT COUNT(*) AS n_items_not_in_scope
    FROM all_items WHERE student_id NOT IN (SELECT student_id FROM in_scope_students)
""")

show("check: s1004 item status", """
    SELECT assessment_id, category, points_earned, points_possible, status
    FROM item_status WHERE student_id = 's1004' ORDER BY due_at
""")


# ---- Step 5: late penalty and final item score ----
# item_status: one row per in-scope student x assessment, with due_at, submitted_at, points and status.
# Penalty = LATE_PCT_PER_DAY of the item's POSSIBLE points per day late, capped at LATE_CAP.
# Any part of a day counts as a full day, so days_late = ceil(hours late / 24).
# Final points: counted -> earned minus penalty (never below 0); missing_zero -> 0;
# excluded_ungraded and upcoming -> NULL (they do not count yet).
con.execute(f"""
    CREATE TEMP VIEW item_final AS
    WITH late AS (
        SELECT
            *,
            CASE WHEN submitted_at > due_at
                 THEN CAST(CEIL(EXTRACT(EPOCH FROM (submitted_at - due_at)) / 86400.0) AS INTEGER)
                 ELSE 0 END AS days_late
        FROM item_status
    ),
    pen AS (
        SELECT
            *,
            CASE WHEN submitted_at IS NULL THEN NULL
                 ELSE CAST(LEAST(days_late * {LATE_PCT_PER_DAY}, {LATE_CAP}) AS DOUBLE) END AS penalty_pct
        FROM late
    )
    SELECT
        *,
        CAST(ROUND(penalty_pct * points_possible, 4) AS DOUBLE) AS penalty_points,
        CAST(CASE
            WHEN status = 'counted'      THEN GREATEST(points_earned - ROUND(penalty_pct * points_possible, 4), 0)
            WHEN status = 'missing_zero' THEN 0
            ELSE NULL
        END AS DOUBLE) AS final_points
    FROM pen
""")

show("check: late items (expect 19 rows: 13 assignments + 6 quizzes; max 4 days)", """
    SELECT student_id, assessment_id, status, days_late, penalty_pct, points_earned, penalty_points, final_points
    FROM item_final WHERE days_late > 0 ORDER BY assessment_id, student_id
""")

show("check: late items by days late", """
    SELECT days_late, COUNT(*) AS n_items FROM item_final WHERE days_late > 0 GROUP BY days_late ORDER BY days_late
""")

show("check: final_points outside 0..points_possible (expect none)", """
    SELECT student_id, assessment_id, final_points, points_possible FROM item_final
    WHERE final_points < 0 OR final_points > points_possible
""")

show("check: final_points NULL by status (expect only excluded_ungraded and upcoming)", """
    SELECT status, COUNT(*) AS n_items, COUNT(final_points) AS n_with_final_points
    FROM item_final GROUP BY status ORDER BY status
""")

show("check: s1004 final items", """
    SELECT assessment_id, status, days_late, points_earned, penalty_points, final_points, points_possible
    FROM item_final WHERE student_id = 's1004' ORDER BY due_at
""")
