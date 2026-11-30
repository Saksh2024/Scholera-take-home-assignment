import sys
import duckdb
from pathlib import Path

DB_PATH = Path(__file__).parent / "data" / "gradebook.duckdb"
con = duckdb.connect(str(DB_PATH), read_only=True)

# Run a subset of sections by passing keywords that appear in the section title:
#   python explore.py                    -> everything
#   python explore.py assignments        -> all assignment sections
#   python explore.py late missing       -> sections with "late" or "missing" in the title
FILTER = [a.lower() for a in sys.argv[1:]]


def show(title, sql):
    if FILTER and not any(f in title.lower() for f in FILTER):
        return
    print(f"\n=== {title} ===")
    res = con.execute(sql)
    print([c[0] for c in res.description])
    for row in res.fetchall():
        print(row)


for t in ["students", "enrollments", "assessments", "questions",
          "responses", "assignment_submissions", "regrades"]:
    show(f"row count: {t}", f"SELECT COUNT(*) AS n FROM {t}")

# ---------------------------------------------------------------- quizzes

show("quizzes: questions, points, students, due", """
    SELECT a.assessment_id,
           a.due_at,
           a.points_possible,
           (SELECT SUM(points) FROM questions q
             WHERE q.assessment_id = a.assessment_id) AS question_points,
           COUNT(DISTINCT r.student_id) AS n_students,
           CASE WHEN a.due_at > TIMESTAMP '2026-11-20 12:00:00'
                THEN 'upcoming' ELSE 'due' END AS status
    FROM assessments a
    JOIN questions q ON q.assessment_id = a.assessment_id
    LEFT JOIN responses r ON r.question_id = q.question_id
    WHERE a.category = 'quiz'
    GROUP BY a.assessment_id, a.due_at, a.points_possible
    ORDER BY a.due_at
""")

show("s1004 quiz scores", """
    SELECT q.assessment_id,
           SUM(r.score)          AS earned,
           COUNT(*)              AS n_answers,
           MIN(r.submitted_at)   AS submitted_at,
           MAX(a.due_at)         AS due_at
    FROM responses r
    JOIN questions q ON q.question_id = r.question_id
    JOIN assessments a ON a.assessment_id = q.assessment_id
    WHERE r.student_id = 's1004' AND a.category = 'quiz'
    GROUP BY q.assessment_id
    ORDER BY q.assessment_id
""")

# ------------------------------------------------------------ assignments

show("assignments: expected vs submitted", """
    WITH expected AS (
        SELECT a.assessment_id, e.student_id
        FROM assessments a
        JOIN enrollments e ON TRUE
        WHERE a.category = 'assignment'
          AND e.student_id NOT LIKE 's9%'
          AND (e.status = 'active' OR a.due_at < e.dropped_at)
    ),
    base AS (
        SELECT a.assessment_id, a.due_at,
               (SELECT COUNT(*) FROM expected x
                 WHERE x.assessment_id = a.assessment_id) AS n_expected,
               (SELECT COUNT(*) FROM expected x
                 JOIN assignment_submissions s USING (assessment_id, student_id)
                 WHERE x.assessment_id = a.assessment_id) AS n_submitted,
               (SELECT COUNT(*) FROM assignment_submissions s
                 WHERE s.assessment_id = a.assessment_id
                   AND s.student_id NOT LIKE 's9%'
                   AND NOT EXISTS (SELECT 1 FROM expected x
                                   WHERE x.assessment_id = s.assessment_id
                                     AND x.student_id = s.student_id)) AS n_extra,
               (SELECT COUNT(*) FROM assignment_submissions s
                 WHERE s.assessment_id = a.assessment_id
                   AND s.student_id LIKE 's9%') AS n_test,
               (SELECT COUNT(*) FROM assignment_submissions s
                 WHERE s.assessment_id = a.assessment_id) AS n_submissions
        FROM assessments a
        WHERE a.category = 'assignment'
    )
    SELECT *,
           n_submitted + n_extra + n_test = n_submissions AS reconciles,
           CASE WHEN due_at > TIMESTAMP '2026-11-20 12:00:00' THEN 'upcoming'
                ELSE CAST(n_expected - n_submitted AS VARCHAR) END AS n_missing
    FROM base
    ORDER BY due_at
""")

LATE_ASSIGNMENTS = """
    SELECT s.assessment_id, s.student_id, e.status,
           s.submitted_at, a.due_at,
           CAST(CEIL(EXTRACT(EPOCH FROM (s.submitted_at - a.due_at)) / 86400) AS INTEGER) AS days_late,
           s.score, a.points_possible
    FROM assignment_submissions s
    JOIN assessments a ON a.assessment_id = s.assessment_id
    JOIN enrollments e ON e.student_id = s.student_id
    WHERE s.submitted_at > a.due_at
      AND s.student_id NOT LIKE 's9%'
"""

show("assignments: late, who and how many days, by assignment", f"""
    WITH l AS ({LATE_ASSIGNMENTS})
    SELECT assessment_id,
           MIN(due_at) AS due_at,
           COUNT(*) AS n_late,
           STRING_AGG(student_id || ' (' || days_late || 'd)', ', '
                      ORDER BY days_late DESC, student_id) AS who_and_days_late
    FROM l
    GROUP BY assessment_id
    ORDER BY assessment_id
""")

show("assignments: ungraded", """
    SELECT s.*, e.status, (s.student_id LIKE 's9%') AS is_test
    FROM assignment_submissions s
    JOIN enrollments e ON e.student_id = s.student_id
    WHERE s.score IS NULL
    ORDER BY s.assessment_id, s.student_id
""")

MISSING_ASSIGNMENTS = """
    SELECT a.assessment_id, a.due_at, e.student_id, e.section, e.status
    FROM assessments a
    JOIN enrollments e ON TRUE
    WHERE a.category = 'assignment'
      AND a.due_at < TIMESTAMP '2026-11-20 12:00:00'
      AND e.student_id NOT LIKE 's9%'
      AND (e.status = 'active' OR a.due_at < e.dropped_at)
      AND NOT EXISTS (SELECT 1 FROM assignment_submissions s
                      WHERE s.student_id = e.student_id
                        AND s.assessment_id = a.assessment_id)
"""

show("assignments: missing, who, by assignment", f"""
    WITH m AS ({MISSING_ASSIGNMENTS})
    SELECT COALESCE(assessment_id, 'TOTAL') AS assessment_id,
           CASE WHEN GROUPING(assessment_id) = 1 THEN NULL ELSE MIN(due_at) END AS due_at,
           COUNT(*) AS n_missing,
           STRING_AGG(student_id, ', ' ORDER BY student_id) AS who
    FROM m
    GROUP BY ROLLUP (assessment_id)
    ORDER BY assessment_id IS NULL, assessment_id
""")

show("assignments: dropped students vs drop date", """
    SELECT e.student_id, e.dropped_at, a.assessment_id, a.due_at,
           CASE WHEN a.due_at < e.dropped_at THEN 'in scope (due before drop)'
                ELSE 'not enrolled at due date' END AS scope,
           s.submitted_at, s.score,
           CASE WHEN s.submission_id IS NULL THEN 'no submission'
                WHEN s.submitted_at > e.dropped_at THEN 'AFTER DROP'
                ELSE 'before drop' END AS submitted_when
    FROM enrollments e
    CROSS JOIN assessments a
    LEFT JOIN assignment_submissions s
           ON s.student_id = e.student_id AND s.assessment_id = a.assessment_id
    WHERE e.status = 'dropped' AND a.category = 'assignment'
    ORDER BY e.student_id, a.due_at
""")
