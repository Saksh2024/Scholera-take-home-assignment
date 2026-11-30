import duckdb
from pathlib import Path

DB_PATH = Path(__file__).parent / "data" / "gradebook.duckdb"
con = duckdb.connect(str(DB_PATH), read_only=True)

def show(title, sql):
    print(f"\n=== {title} ===")
    res = con.execute(sql)
    print([c[0] for c in res.description])
    for row in res.fetchall():
        print(row)

for t in ["students", "enrollments", "assessments", "questions",
          "responses", "assignment_submissions", "regrades"]:
    show(f"row count: {t}", f"SELECT COUNT(*) AS n FROM {t}")

# show("quizzes: questions, points, students, due", """
#     SELECT a.assessment_id,
#            a.due_at,
#            a.points_possible,
#            (SELECT SUM(points) FROM questions q
#              WHERE q.assessment_id = a.assessment_id) AS question_points,
#            COUNT(DISTINCT r.student_id) AS n_students,
#            CASE WHEN a.due_at > TIMESTAMP '2026-11-20 12:00:00'
#                 THEN 'upcoming' ELSE 'due' END AS status
#     FROM assessments a
#     JOIN questions q ON q.assessment_id = a.assessment_id
#     LEFT JOIN responses r ON r.question_id = q.question_id
#     WHERE a.category = 'quiz'
#     GROUP BY a.assessment_id, a.due_at, a.points_possible
#     ORDER BY a.due_at
# """) 
# show("s1004 quiz scores", """
#     SELECT q.assessment_id,
#            SUM(r.score)          AS earned,
#            COUNT(*)              AS n_answers,
#            MIN(r.submitted_at)   AS submitted_at,
#            MAX(a.due_at)         AS due_at
#     FROM responses r
#     JOIN questions q ON q.question_id = r.question_id
#     JOIN assessments a ON a.assessment_id = q.assessment_id
#     WHERE r.student_id = 's1004' AND a.category = 'quiz'
#     GROUP BY q.assessment_id
#     ORDER BY q.assessment_id
# """)
# show("assignments: expected vs submitted", """
#     WITH expected AS (
#         SELECT a.assessment_id, e.student_id
#         FROM assessments a
#         JOIN enrollments e ON TRUE
#         WHERE a.category = 'assignment'
#           AND e.student_id NOT LIKE 's9%'
#           AND (e.status = 'active' OR a.due_at < e.dropped_at)
#     ),
#     base AS (
#         SELECT a.assessment_id, a.due_at,
#                (SELECT COUNT(*) FROM expected x
#                  WHERE x.assessment_id = a.assessment_id) AS n_expected,
#                (SELECT COUNT(*) FROM expected x
#                  JOIN assignment_submissions s USING (assessment_id, student_id)
#                  WHERE x.assessment_id = a.assessment_id) AS n_submitted,
#                (SELECT COUNT(*) FROM assignment_submissions s
#                  WHERE s.assessment_id = a.assessment_id
#                    AND s.student_id NOT LIKE 's9%'
#                    AND NOT EXISTS (SELECT 1 FROM expected x
#                                    WHERE x.assessment_id = s.assessment_id
#                                      AND x.student_id = s.student_id)) AS n_extra,
#                (SELECT COUNT(*) FROM assignment_submissions s
#                  WHERE s.assessment_id = a.assessment_id
#                    AND s.student_id LIKE 's9%') AS n_test,
#                (SELECT COUNT(*) FROM assignment_submissions s
#                  WHERE s.assessment_id = a.assessment_id) AS n_submissions
#         FROM assessments a
#         WHERE a.category = 'assignment'
#     )
#     SELECT *,
#            n_submitted + n_extra + n_test = n_submissions AS reconciles,
#            CASE WHEN due_at > TIMESTAMP '2026-11-20 12:00:00' THEN 'upcoming'
#                 ELSE CAST(n_expected - n_submitted AS VARCHAR) END AS n_missing
#     FROM base
#     ORDER BY due_at
# """)
# show("assignments: late submissions", """
#     SELECT s.assessment_id, s.student_id, e.status,
#            (s.student_id LIKE 's9%') AS is_test,
#            s.submitted_at, a.due_at,
#            CEIL(EXTRACT(EPOCH FROM (s.submitted_at - a.due_at)) / 86400) AS days_late,
#            s.score, a.points_possible
#     FROM assignment_submissions s
#     JOIN assessments a ON a.assessment_id = s.assessment_id
#     JOIN enrollments e ON e.student_id = s.student_id
#     WHERE s.submitted_at > a.due_at
#     ORDER BY s.assessment_id, s.submitted_at
# """)
# show("assignments: ungraded", """
#     SELECT s.*, e.status, (s.student_id LIKE 's9%') AS is_test
#     FROM assignment_submissions s
#     JOIN enrollments e ON e.student_id = s.student_id
#     WHERE s.score IS NULL
#     ORDER BY s.assessment_id, s.student_id
# """)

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