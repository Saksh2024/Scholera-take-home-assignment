import sys
import duckdb
from pathlib import Path

DB_PATH = Path(__file__).parent / "data" / "gradebook.duckdb"
con = duckdb.connect(str(DB_PATH), read_only=True)

# Run a subset of sections by passing keywords. A section runs only if its title
# contains ALL the keywords, so more words = narrower:
#   python explore.py                    -> everything
#   python explore.py quizzes            -> every quizzes section
#   python explore.py quizzes late       -> only the quizzes late table
#   python explore.py midterm late       -> only the midterm late table
#   python explore.py topics             -> the topic tables
FILTER = [a.lower() for a in sys.argv[1:]]


def show(title, sql):
    if FILTER and not all(f in title.lower() for f in FILTER):
        return
    print(f"\n=== {title} ===")
    res = con.execute(sql)
    print([c[0] for c in res.description])
    for row in res.fetchall():
        print(row)


show("rowcounts: all tables", """
    SELECT 'students' AS tbl, COUNT(*) AS n FROM students
    UNION ALL SELECT 'enrollments', COUNT(*) FROM enrollments
    UNION ALL SELECT 'assessments', COUNT(*) FROM assessments
    UNION ALL SELECT 'questions', COUNT(*) FROM questions
    UNION ALL SELECT 'responses', COUNT(*) FROM responses
    UNION ALL SELECT 'assignment_submissions', COUNT(*) FROM assignment_submissions
    UNION ALL SELECT 'regrades', COUNT(*) FROM regrades
""")

# ------------------------------------------------------------- people

show("people: population (students, not submissions)", """
    SELECT COUNT(*)                                                         AS n_total,
           COUNT(*) FILTER (WHERE student_id LIKE 's9%')                    AS n_test,
           COUNT(*) FILTER (WHERE student_id NOT LIKE 's9%')                AS n_real,
           COUNT(*) FILTER (WHERE student_id NOT LIKE 's9%'
                              AND status = 'active')                        AS n_real_active,
           COUNT(*) FILTER (WHERE student_id NOT LIKE 's9%'
                              AND status = 'dropped')                       AS n_real_dropped,
           COUNT(*) FILTER (WHERE student_id LIKE 's9%'
                              AND status = 'active')                        AS n_test_active
    FROM enrollments
""")

# ---------------------------------------------------------------- quizzes

show("quizzes: structure, points, students, due", """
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

def expected_vs_submitted(title, category_filter, submitters_sql):
    """One row per assessment. All counts are numbers of STUDENTS.

    n_real_active         : real students with status active
    n_dropped_after_due   : dropped students who dropped AFTER this was due
                            (dropped BEFORE the due date are not counted)
    n_expected            : n_real_active + n_dropped_after_due
    n_real_active_submitted / n_dropped_submitted / n_test_submitted
    n_other_submitted     : submitted but in none of the groups above (should be 0)
    n_missing             : n_expected - (n_real_active_submitted + n_dropped_submitted)
                            ('upcoming' if not due yet)
    """
    show(title, f"""
    WITH sub AS ({submitters_sql}),
    expected AS (
        SELECT a.assessment_id, e.student_id,
               CASE WHEN e.status = 'active' THEN 'real_active'
                    ELSE 'dropped_after_due' END AS grp
        FROM assessments a
        JOIN enrollments e ON TRUE
        WHERE {category_filter}
          AND e.student_id NOT LIKE 's9%'
          AND (e.status = 'active' OR a.due_at < e.dropped_at)
    ),
    base AS (
        SELECT a.assessment_id, a.due_at,
               (SELECT COUNT(*) FROM expected x
                 WHERE x.assessment_id = a.assessment_id AND x.grp = 'real_active')
                   AS n_real_active,
               (SELECT COUNT(*) FROM expected x
                 WHERE x.assessment_id = a.assessment_id AND x.grp = 'dropped_after_due')
                   AS n_dropped_after_due,
               (SELECT COUNT(*) FROM expected x
                 JOIN sub USING (assessment_id, student_id)
                 WHERE x.assessment_id = a.assessment_id AND x.grp = 'real_active')
                   AS n_real_active_submitted,
               (SELECT COUNT(*) FROM expected x
                 JOIN sub USING (assessment_id, student_id)
                 WHERE x.assessment_id = a.assessment_id AND x.grp = 'dropped_after_due')
                   AS n_dropped_submitted,
               (SELECT COUNT(*) FROM sub
                 WHERE sub.assessment_id = a.assessment_id
                   AND sub.student_id LIKE 's9%') AS n_test_submitted,
               (SELECT COUNT(*) FROM sub
                 WHERE sub.assessment_id = a.assessment_id
                   AND sub.student_id NOT LIKE 's9%'
                   AND NOT EXISTS (SELECT 1 FROM expected x
                                   WHERE x.assessment_id = sub.assessment_id
                                     AND x.student_id = sub.student_id)) AS n_other_submitted,
               (SELECT COUNT(*) FROM sub
                 WHERE sub.assessment_id = a.assessment_id) AS n_all_submitters
        FROM assessments a
        WHERE {category_filter}
    )
    SELECT assessment_id, due_at,
           n_real_active, n_dropped_after_due,
           n_real_active + n_dropped_after_due AS n_expected,
           n_real_active_submitted, n_dropped_submitted, n_test_submitted, n_other_submitted,
           n_real_active_submitted + n_dropped_submitted + n_test_submitted + n_other_submitted
               = n_all_submitters AS reconciles,
           CASE WHEN due_at > TIMESTAMP '2026-11-20 12:00:00' THEN 'upcoming'
                ELSE CAST(n_real_active + n_dropped_after_due
                          - n_real_active_submitted - n_dropped_submitted AS VARCHAR)
           END AS n_missing
    FROM base
    ORDER BY due_at
    """)


expected_vs_submitted(
    "assignments: expected vs submitted",
    "a.category = 'assignment'",
    "SELECT student_id, assessment_id FROM assignment_submissions")

expected_vs_submitted(
    "quizzes: expected vs submitted",
    "a.category = 'quiz'",
    """SELECT DISTINCT r.student_id, q.assessment_id
       FROM responses r JOIN questions q USING (question_id)""")

expected_vs_submitted(
    "midterm: expected vs submitted",
    "a.category = 'midterm'",
    """SELECT DISTINCT r.student_id, q.assessment_id
       FROM responses r JOIN questions q USING (question_id)""")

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


# ------------------------------------------------- quizzes and midterm, by item
# Quizzes and the midterm are graded per question in `responses`.
# A regraded answer appears twice (old row + new row); LATEST_RESPONSES keeps the
# row with the latest graded_at per (student, question), as the syllabus says.

LATEST_RESPONSES = """
    SELECT * FROM responses
    QUALIFY ROW_NUMBER() OVER (PARTITION BY student_id, question_id
                               ORDER BY graded_at DESC) = 1
"""


def item_checks(label, cat):
    show(f"{label}: summary per item (test accounts excluded, regrades applied)", f"""
        WITH lr AS ({LATEST_RESPONSES})
        SELECT a.assessment_id, a.due_at, a.points_possible,
               COUNT(DISTINCT q.question_id)                           AS n_questions,
               COUNT(DISTINCT lr.student_id)                           AS n_students_answered,
               COUNT(lr.response_id)                                   AS n_answers,
               COUNT(*) FILTER (WHERE lr.response_id IS NOT NULL
                                  AND lr.score IS NULL)                AS n_ungraded_answers,
               ROUND(100.0 * SUM(lr.score)
                     / SUM(q.points) FILTER (WHERE lr.score IS NOT NULL), 1) AS pct_earned
        FROM assessments a
        JOIN questions q ON q.assessment_id = a.assessment_id
        LEFT JOIN lr ON lr.question_id = q.question_id AND lr.student_id NOT LIKE 's9%'
        WHERE a.category = '{cat}'
        GROUP BY a.assessment_id, a.due_at, a.points_possible
        ORDER BY a.due_at
    """)

    show(f"{label}: ungraded answers, by item", f"""
        SELECT q.assessment_id,
               COUNT(*)                                        AS n_ungraded_answers,
               COUNT(DISTINCT r.student_id)                    AS n_students,
               STRING_AGG(DISTINCT r.question_id, ', ')        AS questions,
               STRING_AGG(DISTINCT r.student_id, ', ')         AS who
        FROM responses r JOIN questions q USING (question_id) JOIN assessments a USING (assessment_id)
        WHERE r.score IS NULL AND a.category = '{cat}'
        GROUP BY q.assessment_id ORDER BY 1
    """)

    show(f"{label}: late, who and how many days, by item", f"""
        WITH sit AS (
            SELECT q.assessment_id, r.student_id, MIN(r.submitted_at) AS submitted_at
            FROM responses r JOIN questions q USING (question_id)
            WHERE r.student_id NOT LIKE 's9%'
            GROUP BY q.assessment_id, r.student_id),
        l AS (
            SELECT a.assessment_id, a.due_at, sit.student_id,
                   CAST(CEIL(EXTRACT(EPOCH FROM (sit.submitted_at - a.due_at)) / 86400) AS INTEGER) AS days_late
            FROM sit JOIN assessments a USING (assessment_id)
            WHERE a.category = '{cat}' AND sit.submitted_at > a.due_at)
        SELECT assessment_id, MIN(due_at) AS due_at, COUNT(*) AS n_late,
               STRING_AGG(student_id || ' (' || days_late || 'd)', ', '
                          ORDER BY days_late DESC, student_id) AS who_and_days_late
        FROM l GROUP BY assessment_id ORDER BY assessment_id
    """)

    show(f"{label}: missing, who, by item (real students enrolled at due date)", f"""
        WITH m AS (
            SELECT a.assessment_id, a.due_at, e.student_id
            FROM assessments a JOIN enrollments e ON TRUE
            WHERE a.category = '{cat}'
              AND a.due_at < TIMESTAMP '2026-11-20 12:00:00'
              AND e.student_id NOT LIKE 's9%'
              AND (e.status = 'active' OR a.due_at < e.dropped_at)
              AND NOT EXISTS (SELECT 1 FROM responses r JOIN questions q USING (question_id)
                              WHERE r.student_id = e.student_id
                                AND q.assessment_id = a.assessment_id))
        SELECT assessment_id, MIN(due_at) AS due_at, COUNT(*) AS n_missing,
               STRING_AGG(student_id, ', ' ORDER BY student_id) AS who
        FROM m GROUP BY assessment_id ORDER BY assessment_id
    """)


item_checks("quizzes", "quiz")
item_checks("midterm", "midterm")

show("midterm: regraded answers (both rows; kept = the newest, used for the grade)", """
    SELECT r.student_id, r.question_id, r.score, r.graded_at,
           ROW_NUMBER() OVER (PARTITION BY r.student_id, r.question_id
                              ORDER BY r.graded_at DESC) = 1 AS kept,
           g.old_score, g.new_score, g.reason
    FROM responses r
    LEFT JOIN regrades g ON g.student_id = r.student_id AND g.question_id = r.question_id
    WHERE (r.student_id, r.question_id) IN
          (SELECT student_id, question_id FROM responses GROUP BY ALL HAVING COUNT(*) > 1)
    ORDER BY r.student_id, r.question_id, r.graded_at
""")

show("midterm: s1004 total, counting every row vs only the newest row per question", """
    SELECT 'WRONG: add up every row, including the old pre-regrade row' AS method, SUM(score) AS midterm_points, COUNT(*) AS n_rows
    FROM responses r JOIN questions q USING (question_id)
    WHERE r.student_id = 's1004' AND q.assessment_id = 'midterm'
    UNION ALL
    SELECT 'RIGHT: only the newest row per question', SUM(score), COUNT(*)
    FROM (SELECT * FROM responses QUALIFY ROW_NUMBER() OVER (PARTITION BY student_id, question_id
                                                             ORDER BY graded_at DESC) = 1) r
    JOIN questions q USING (question_id)
    WHERE r.student_id = 's1004' AND q.assessment_id = 'midterm'
""")

# ------------------------------------- multiple choice vs written, topics, quiz vs midterm

def multiple_choice_checks(label, cat):
    base = f"""
        WITH lr AS ({LATEST_RESPONSES}),
        mc AS (
            SELECT lr.question_id, q.assessment_id, q.topic, q.answer_key, lr.answer
            FROM lr JOIN questions q USING (question_id) JOIN assessments a USING (assessment_id)
            WHERE q.kind = 'multiple_choice' AND a.category = '{cat}'
              AND lr.student_id NOT LIKE 's9%' AND lr.score IS NOT NULL),
        cnt AS (SELECT question_id, answer, COUNT(*) AS n FROM mc GROUP BY ALL),
        top AS (
            SELECT question_id, answer AS most_chosen, n AS n_chose_most
            FROM (SELECT *, ROW_NUMBER() OVER (PARTITION BY question_id ORDER BY n DESC) AS rk FROM cnt)
            WHERE rk = 1),
        agg AS (
            SELECT question_id, ANY_VALUE(assessment_id) AS assessment_id, ANY_VALUE(topic) AS topic,
                   ANY_VALUE(answer_key) AS answer_key, COUNT(*) AS n_answered,
                   COUNT(*) FILTER (WHERE answer = answer_key) AS n_correct
            FROM mc GROUP BY question_id),
        q AS (
            SELECT agg.*, ROUND(100.0 * n_correct / n_answered, 1) AS pct_correct,
                   top.most_chosen, top.n_chose_most,
                   (n_correct * 2 < n_answered) AS majority_wrong
            FROM agg JOIN top USING (question_id))
    """
    show(f"{label}: multiple choice, % correct per question (majority_wrong = most students chose a wrong answer)",
         base + "SELECT * FROM q ORDER BY pct_correct, question_id")
    show(f"{label}: multiple choice, how many questions had a majority-wrong answer",
         base + """SELECT COUNT(*) AS n_mc_questions,
                          COUNT(*) FILTER (WHERE majority_wrong) AS n_majority_wrong,
                          STRING_AGG(question_id, ', ') FILTER (WHERE majority_wrong) AS which
                   FROM q""")


multiple_choice_checks("midterm", "midterm")
multiple_choice_checks("quizzes", "quiz")

show("midterm: written (subjective) questions, points earned and ungraded", f"""
    WITH lr AS ({LATEST_RESPONSES})
    SELECT lr.question_id, q.topic, q.points,
           COUNT(*)                                   AS n_answers,
           COUNT(lr.score)                            AS n_graded,
           COUNT(*) - COUNT(lr.score)                 AS n_ungraded,
           ROUND(AVG(lr.score), 2)                    AS avg_score,
           ROUND(100.0 * SUM(lr.score) / (COUNT(lr.score) * q.points), 1) AS pct_earned
    FROM lr JOIN questions q USING (question_id)
    WHERE q.kind = 'written' AND lr.student_id NOT LIKE 's9%'
    GROUP BY lr.question_id, q.topic, q.points
    ORDER BY lr.question_id
""")


# ------------------------------------------------------------ quizzes: topics
# Quizzes only: 6 quizzes x 5 multiple-choice questions x 2 points = 60 points.
# Quiz 6 is not yet due, so it counts in the weightage but has no scores.

show("quizzes: topic weightage and scores (which quizzes cover each topic)", f"""
    WITH lr AS ({LATEST_RESPONSES}),
    w AS (
        SELECT q.topic, COUNT(*) AS n_questions, SUM(q.points) AS points,
               STRING_AGG(DISTINCT q.assessment_id, ', ' ORDER BY q.assessment_id) AS quizzes
        FROM questions q JOIN assessments a USING (assessment_id)
        WHERE a.category = 'quiz' GROUP BY q.topic),
    sc AS (
        SELECT q.topic, COUNT(*) AS n_graded_answers,
               SUM(lr.score) AS earned, SUM(q.points) AS possible
        FROM lr JOIN questions q USING (question_id) JOIN assessments a USING (assessment_id)
        WHERE a.category = 'quiz' AND lr.student_id NOT LIKE 's9%' AND lr.score IS NOT NULL
        GROUP BY q.topic)
    SELECT w.topic, w.n_questions, w.points,
           ROUND(100.0 * w.points / SUM(w.points) OVER (), 1) AS weight_pct,
           w.quizzes, sc.n_graded_answers,
           ROUND(100.0 * sc.earned / sc.possible, 1) AS pct_earned
    FROM w LEFT JOIN sc USING (topic)
    ORDER BY pct_earned
""")

show("quizzes: score per quiz and topic", f"""
    WITH lr AS ({LATEST_RESPONSES})
    SELECT q.assessment_id, q.topic, COUNT(DISTINCT q.question_id) AS n_questions,
           ROUND(100.0 * SUM(lr.score) / SUM(q.points), 1) AS pct_earned
    FROM lr JOIN questions q USING (question_id) JOIN assessments a USING (assessment_id)
    WHERE a.category = 'quiz' AND lr.student_id NOT LIKE 's9%' AND lr.score IS NOT NULL
    GROUP BY q.assessment_id, q.topic
    ORDER BY q.assessment_id, q.topic
""")

# ----------------------------------------------- midterm: objective vs subjective
# Midterm only: 6 multiple-choice (objective) + 4 written (subjective), 5 points each = 50.

show("midterm: objective vs subjective, weightage and scores", f"""
    WITH lr AS ({LATEST_RESPONSES}),
    w AS (
        SELECT q.kind, COUNT(*) AS n_questions, SUM(q.points) AS points
        FROM questions q WHERE q.assessment_id = 'midterm' GROUP BY q.kind),
    sc AS (
        SELECT q.kind, COUNT(*) AS n_graded_answers, SUM(lr.score) AS earned, SUM(q.points) AS possible
        FROM lr JOIN questions q USING (question_id)
        WHERE q.assessment_id = 'midterm' AND lr.student_id NOT LIKE 's9%' AND lr.score IS NOT NULL
        GROUP BY q.kind),
    ung AS (
        SELECT q.kind, COUNT(*) AS n_ungraded
        FROM lr JOIN questions q USING (question_id)
        WHERE q.assessment_id = 'midterm' AND lr.student_id NOT LIKE 's9%' AND lr.score IS NULL
        GROUP BY q.kind)
    SELECT CASE w.kind WHEN 'multiple_choice' THEN 'objective (multiple choice)'
                       ELSE 'subjective (written)' END AS part,
           w.n_questions, w.points,
           ROUND(100.0 * w.points / SUM(w.points) OVER (), 1) AS weight_pct,
           sc.n_graded_answers, COALESCE(ung.n_ungraded, 0) AS n_ungraded_answers,
           ROUND(100.0 * sc.earned / sc.possible, 1) AS pct_earned
    FROM w LEFT JOIN sc USING (kind) LEFT JOIN ung USING (kind)
""")

show("midterm: topic weightage and scores, objective vs subjective", f"""
    WITH lr AS ({LATEST_RESPONSES}),
    w AS (
        SELECT q.topic, q.kind, COUNT(*) AS n_questions, SUM(q.points) AS points
        FROM questions q WHERE q.assessment_id = 'midterm' GROUP BY q.topic, q.kind),
    sc AS (
        SELECT q.topic, q.kind, COUNT(*) AS n_graded_answers, SUM(lr.score) AS earned, SUM(q.points) AS possible
        FROM lr JOIN questions q USING (question_id)
        WHERE q.assessment_id = 'midterm' AND lr.student_id NOT LIKE 's9%' AND lr.score IS NOT NULL
        GROUP BY q.topic, q.kind)
    SELECT w.topic,
           CASE w.kind WHEN 'multiple_choice' THEN 'objective' ELSE 'subjective' END AS part,
           w.n_questions, w.points,
           ROUND(100.0 * w.points / SUM(w.points) OVER (), 1) AS weight_pct_of_midterm,
           sc.n_graded_answers,
           ROUND(100.0 * sc.earned / sc.possible, 1) AS pct_earned
    FROM w LEFT JOIN sc USING (topic, kind)
    ORDER BY w.topic, w.kind
""")

show("midterm: topic weightage and scores (objective and subjective together)", f"""
    WITH lr AS ({LATEST_RESPONSES}),
    w AS (
        SELECT q.topic, COUNT(*) AS n_questions, SUM(q.points) AS points
        FROM questions q WHERE q.assessment_id = 'midterm' GROUP BY q.topic),
    sc AS (
        SELECT q.topic, COUNT(*) AS n_graded_answers, SUM(lr.score) AS earned, SUM(q.points) AS possible
        FROM lr JOIN questions q USING (question_id)
        WHERE q.assessment_id = 'midterm' AND lr.student_id NOT LIKE 's9%' AND lr.score IS NOT NULL
        GROUP BY q.topic)
    SELECT w.topic, w.n_questions, w.points,
           ROUND(100.0 * w.points / SUM(w.points) OVER (), 1) AS weight_pct_of_midterm,
           sc.n_graded_answers,
           ROUND(100.0 * sc.earned / sc.possible, 1) AS pct_earned
    FROM w LEFT JOIN sc USING (topic)
    ORDER BY pct_earned
""")

# ------------------------------------------------------------------- compare
# Only these tables put quizzes and the midterm side by side. They say 'exam' instead of
# 'midterm' in the title, so the keyword 'midterm' never pulls them in.

show("compare: topic weights and scores, quiz vs exam-objective vs exam-subjective", f"""
    WITH lr AS ({LATEST_RESPONSES}),
    w AS (
        SELECT q.topic,
               SUM(q.points) FILTER (WHERE a.category = 'quiz')    AS quiz_pts,
               SUM(q.points) FILTER (WHERE a.category = 'midterm') AS mid_pts
        FROM questions q JOIN assessments a USING (assessment_id) GROUP BY q.topic),
    tot AS (
        SELECT SUM(q.points) FILTER (WHERE a.category = 'quiz')    AS quiz_total,
               SUM(q.points) FILTER (WHERE a.category = 'midterm') AS mid_total
        FROM questions q JOIN assessments a USING (assessment_id)),
    s AS (
        SELECT q.topic,
               100.0 * SUM(lr.score) FILTER (WHERE a.category = 'quiz')
                     / SUM(q.points) FILTER (WHERE a.category = 'quiz')                       AS quiz_pct,
               100.0 * SUM(lr.score) FILTER (WHERE a.category = 'midterm' AND q.kind = 'multiple_choice')
                     / SUM(q.points) FILTER (WHERE a.category = 'midterm' AND q.kind = 'multiple_choice') AS mid_objective_pct,
               100.0 * SUM(lr.score) FILTER (WHERE a.category = 'midterm' AND q.kind = 'written')
                     / SUM(q.points) FILTER (WHERE a.category = 'midterm' AND q.kind = 'written')        AS mid_subjective_pct,
               100.0 * SUM(lr.score) FILTER (WHERE a.category = 'midterm')
                     / SUM(q.points) FILTER (WHERE a.category = 'midterm')                    AS mid_all_pct
        FROM lr JOIN questions q USING (question_id) JOIN assessments a USING (assessment_id)
        WHERE lr.student_id NOT LIKE 's9%' AND lr.score IS NOT NULL
        GROUP BY q.topic)
    SELECT w.topic,
           ROUND(100.0 * COALESCE(w.quiz_pts, 0) / tot.quiz_total, 1) AS quiz_weight_pct,
           ROUND(100.0 * COALESCE(w.mid_pts, 0) / tot.mid_total, 1)   AS midterm_weight_pct,
           ROUND(100.0 * COALESCE(w.mid_pts, 0) / tot.mid_total
                 - 100.0 * COALESCE(w.quiz_pts, 0) / tot.quiz_total, 1) AS weight_gap_midterm_minus_quiz,
           ROUND(s.quiz_pct, 1)         AS quiz_pct,
           ROUND(s.mid_objective_pct, 1)  AS midterm_objective_pct,
           ROUND(s.mid_subjective_pct, 1) AS midterm_subjective_pct,
           ROUND(s.mid_all_pct, 1)        AS midterm_all_pct,
           ROUND(s.quiz_pct - s.mid_all_pct, 1) AS quiz_minus_midterm
    FROM w CROSS JOIN tot LEFT JOIN s USING (topic)
    ORDER BY w.topic
""")

show("compare: each quiz and topic vs the exam on the same topic", f"""
    WITH lr AS ({LATEST_RESPONSES}),
    scored AS (
        SELECT q.assessment_id, a.category, q.topic, q.question_id, lr.score, q.points
        FROM lr JOIN questions q USING (question_id) JOIN assessments a USING (assessment_id)
        WHERE lr.student_id NOT LIKE 's9%' AND lr.score IS NOT NULL),
    mid AS (
        SELECT topic, ROUND(100.0 * SUM(score) / SUM(points), 1) AS midterm_pct
        FROM scored WHERE category = 'midterm' GROUP BY topic)
    SELECT s.assessment_id, s.topic,
           COUNT(DISTINCT s.question_id)                      AS n_questions,
           ROUND(100.0 * SUM(s.score) / SUM(s.points), 1)     AS quiz_pct,
           mid.midterm_pct,
           ROUND(100.0 * SUM(s.score) / SUM(s.points) - mid.midterm_pct, 1) AS quiz_minus_midterm
    FROM scored s LEFT JOIN mid ON mid.topic = s.topic
    WHERE s.category = 'quiz'
    GROUP BY s.assessment_id, s.topic, mid.midterm_pct
    ORDER BY s.assessment_id, s.topic
""")
