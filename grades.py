import csv
import os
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

# ---- Who is in the numbers (switches for the video) ----
# INCLUDE_TEST_ACCOUNTS: test accounts (s9...) get a grade AND count in class statistics.
# Off by default: they are not real students and their perfect scores would inflate averages.
INCLUDE_TEST_ACCOUNTS = False
# STATS_INCLUDE_DROPPED_STUDENTS: dropped students' work counts in class statistics only.
# They never get a grade (syllabus). Their work counts only if due before their dropped_at.
STATS_INCLUDE_DROPPED_STUDENTS = False

# GRADES_DB / GRADES_OUT_DIR let checks.py run this script on a modified copy of the data without
# touching data/ or the real grades.csv. Normally neither is set.
DB_PATH = Path(os.environ.get("GRADES_DB", Path(__file__).parent / "data" / "gradebook.duckdb"))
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

# Who gets a grade: active students; test accounts (s9...) only if INCLUDE_TEST_ACCOUNTS.
# Dropped students never get a grade.
con.execute(f"""
    CREATE TEMP VIEW in_scope_students AS
    SELECT student_id
    FROM enrollments
    WHERE status = 'active' AND (student_id NOT LIKE 's9%' OR {INCLUDE_TEST_ACCOUNTS})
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

show("check: in-scope students (expect 47 with default switches, 49 with test accounts)", """
    SELECT COUNT(*) AS n_in_scope_students FROM in_scope_students
""")

show("check: item status counts (default switches: counted 402, excluded_ungraded 12, missing_zero 9, upcoming 94)", """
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


# ---- Step 6: drop the lowest quiz ----
# item_final: one row per in-scope student x assessment with final_points and status.
# Only quizzes that count (counted or missing_zero) compete, ranked by percentage after the late
# penalty. The lowest DROP_LOWEST_QUIZ are dropped, but only if the student has at least
# MIN_QUIZZES_TO_DROP such quizzes. Ties: every quiz is out of 10 points, so tied quizzes are worth
# the same points and dropping either gives the same grade; the earlier due date is dropped so the
# result is repeatable.
con.execute(f"""
    CREATE TEMP VIEW quiz_drops AS
    WITH q AS (
        SELECT student_id, assessment_id, status, due_at,
               final_points / points_possible AS pct
        FROM item_final
        WHERE category = 'quiz' AND status IN ('counted', 'missing_zero')
    ),
    r AS (
        SELECT *,
               COUNT(*) OVER (PARTITION BY student_id) AS n_quizzes_counting,
               ROW_NUMBER() OVER (PARTITION BY student_id ORDER BY pct ASC, due_at ASC) AS lowest_rank
        FROM q
    )
    SELECT *,
           (n_quizzes_counting >= {MIN_QUIZZES_TO_DROP} AND lowest_rank <= {DROP_LOWEST_QUIZ}) AS dropped
    FROM r
""")

# Every item with its drop flag, and whether it counts toward the grade.
con.execute("""
    CREATE TEMP VIEW item_counted AS
    SELECT
        f.*,
        COALESCE(d.dropped, FALSE) AS quiz_dropped,
        (f.status IN ('counted', 'missing_zero') AND NOT COALESCE(d.dropped, FALSE)) AS counts_toward_grade
    FROM item_final f
    LEFT JOIN quiz_drops d
        ON d.student_id = f.student_id AND d.assessment_id = f.assessment_id
""")

show("check: dropped quizzes by status (expect 47 dropped: 43 counted + 4 missing_zero)", """
    SELECT status, COUNT(*) AS n_dropped_quizzes FROM quiz_drops WHERE dropped GROUP BY status ORDER BY status
""")

show("check: students with more than the allowed dropped quizzes (expect none)", f"""
    SELECT student_id, COUNT(*) AS n_dropped FROM quiz_drops WHERE dropped
    GROUP BY student_id HAVING COUNT(*) > {DROP_LOWEST_QUIZ}
""")

show("check: students with fewer than the minimum counting quizzes (info, expect none)", f"""
    SELECT student_id, COUNT(*) AS n_quizzes_counting FROM quiz_drops
    GROUP BY student_id HAVING COUNT(*) < {MIN_QUIZZES_TO_DROP}
""")

show("check: dropped quizzes that were missing (expect 4: s1012, s1026, s1033, s1039)", """
    SELECT student_id, assessment_id, pct FROM quiz_drops
    WHERE dropped AND status = 'missing_zero' ORDER BY student_id
""")

show("check: dropped quizzes that were late (info)", """
    SELECT d.student_id, d.assessment_id, f.days_late, f.points_earned, f.final_points, d.pct
    FROM quiz_drops d JOIN item_final f USING (student_id, assessment_id)
    WHERE d.dropped AND f.days_late > 0 ORDER BY d.student_id
""")

show("check: students whose lowest quiz is tied with the next lowest (info; does not change any grade)", """
    SELECT a.student_id, a.assessment_id AS dropped_quiz, b.assessment_id AS tied_quiz, a.pct
    FROM quiz_drops a JOIN quiz_drops b
      ON a.student_id = b.student_id AND a.lowest_rank = 1 AND b.lowest_rank = 2 AND a.pct = b.pct
    ORDER BY a.student_id
""")

show("check: s1004 quizzes with drop flag", """
    SELECT assessment_id, status, days_late, final_points, points_possible, quiz_dropped
    FROM item_counted WHERE student_id = 's1004' AND category = 'quiz' ORDER BY due_at
""")

show("check: s1012 quizzes with drop flag", """
    SELECT assessment_id, status, days_late, final_points, points_possible, quiz_dropped
    FROM item_counted WHERE student_id = 's1012' AND category = 'quiz' ORDER BY due_at
""")


# ---- Step 7: category scores and the weighted grade ----
# item_counted: every in-scope student x assessment; counts_toward_grade marks the rows that count
# (counted or missing_zero, and not the dropped quiz).
# Category score = points earned / points possible over the rows that count (points, not an average
# of percentages). Grade = weighted average of the categories that have something counting; if a
# category is empty it is left out and the other weights are scaled up to add to 100%.
_weights_values = ", ".join(f"('{c}', {w})" for c, w in WEIGHTS.items())
con.execute(f"""
    CREATE TEMP VIEW weights AS
    SELECT category, CAST(weight AS DOUBLE) AS weight FROM (VALUES {_weights_values}) AS t(category, weight)
""")

con.execute("""
    CREATE TEMP VIEW category_scores AS
    SELECT
        s.student_id,
        w.category,
        w.weight,
        COUNT(i.assessment_id)                AS n_items_counted,
        SUM(i.final_points)                   AS points_earned,
        SUM(i.points_possible)                AS points_possible,
        SUM(i.final_points) / SUM(i.points_possible) AS category_score
    FROM in_scope_students s
    CROSS JOIN weights w
    LEFT JOIN item_counted i
        ON i.student_id = s.student_id AND i.category = w.category AND i.counts_toward_grade
    GROUP BY s.student_id, w.category, w.weight
""")

con.execute("""
    CREATE TEMP VIEW student_grades AS
    SELECT
        student_id,
        100 * SUM(category_score * weight) / SUM(weight) FILTER (WHERE category_score IS NOT NULL) AS grade,
        SUM(weight) FILTER (WHERE category_score IS NOT NULL)                                       AS weight_used,
        COUNT(*) FILTER (WHERE category_score IS NULL)                                              AS n_categories_empty,
        100 * MAX(category_score) FILTER (WHERE category = 'quiz')       AS quiz_pct,
        100 * MAX(category_score) FILTER (WHERE category = 'assignment') AS assignment_pct,
        100 * MAX(category_score) FILTER (WHERE category = 'midterm')    AS midterm_pct
    FROM category_scores
    GROUP BY student_id
""")

show("check: one row per student and category (default switches: 141 rows = 47 x 3, no duplicates)", """
    SELECT COUNT(*) AS n_rows, COUNT(DISTINCT (student_id, category)) AS n_distinct FROM category_scores
""")

show("check: students with an empty category (expect 5 midterms: s1001, s1009, s1012, s1027, s1028)", """
    SELECT student_id, category FROM category_scores WHERE category_score IS NULL ORDER BY student_id
""")

show("check: grades, count and range (default switches: 47 grades, none NULL, between 0 and 100)", """
    SELECT COUNT(*) AS n_students, COUNT(grade) AS n_with_grade,
           ROUND(MIN(grade), 2) AS min_grade, ROUND(MAX(grade), 2) AS max_grade, ROUND(AVG(grade), 2) AS mean_grade
    FROM student_grades
""")

show("check: grades outside 0..100 or NULL (expect none)", """
    SELECT student_id, grade FROM student_grades WHERE grade IS NULL OR grade < 0 OR grade > 100
""")

show("check: weights used per student (expect 1.0 when nothing is empty, 0.7 when the midterm is empty)", """
    SELECT n_categories_empty, ROUND(weight_used, 2) AS weight_used_before_rescale, COUNT(*) AS n_students
    FROM student_grades GROUP BY 1, 2 ORDER BY 1
""")

show("check: dropped students (and test accounts, unless switched on) in grades (expect none)", f"""
    SELECT g.student_id FROM student_grades g
    JOIN enrollments e USING (student_id)
    WHERE e.status = 'dropped' OR (g.student_id LIKE 's9%' AND NOT {INCLUDE_TEST_ACCOUNTS})
""")

# ---- Statistics population (separate from the grade population) ----
con.execute(f"""
    CREATE TEMP VIEW stats_students AS
    SELECT
        e.student_id,
        e.section,
        e.dropped_at,
        (e.student_id LIKE 's9%')   AS is_test,
        (e.status = 'dropped')      AS is_dropped
    FROM enrollments e
    WHERE (e.student_id NOT LIKE 's9%' OR {INCLUDE_TEST_ACCOUNTS})
      AND (e.status <> 'dropped'       OR {STATS_INCLUDE_DROPPED_STUDENTS})
""")

# Submitted items of the statistics population; a dropped student's work counts only if due before dropped_at.
con.execute("""
    CREATE TEMP VIEW stats_items AS
    SELECT st.student_id, st.section, i.assessment_id, a.category, a.due_at,
           i.points_earned, i.points_possible, i.submitted_at, i.n_ungraded
    FROM all_items i
    JOIN assessments a ON a.assessment_id = i.assessment_id
    JOIN stats_students st ON st.student_id = i.student_id
    WHERE st.dropped_at IS NULL OR a.due_at < st.dropped_at
""")

show("check: statistics population (changes with STATS_INCLUDE_* switches)", f"""
    SELECT {INCLUDE_TEST_ACCOUNTS} AS include_test, {STATS_INCLUDE_DROPPED_STUDENTS} AS include_dropped,
           COUNT(*) AS n_students, COUNT(*) FILTER (WHERE is_test) AS n_test, COUNT(*) FILTER (WHERE is_dropped) AS n_dropped
    FROM stats_students
""")

show("check: stats hw average % (graded work only), current switches", """
    SELECT assessment_id, COUNT(*) AS n_students, ROUND(AVG(100.0 * points_earned / points_possible), 1) AS avg_pct
    FROM stats_items WHERE category = 'assignment' AND n_ungraded = 0
    GROUP BY assessment_id ORDER BY assessment_id
""")

show("check: stats scope sensitivity, hw average % under each setting (expect hw1 78.1 with dropped, 79.0 with test too)", """
    SELECT i.assessment_id,
        ROUND(AVG(100.0 * i.points_earned / i.points_possible) FILTER (WHERE NOT is_test AND NOT is_dropped), 1) AS graded_students_only,
        ROUND(AVG(100.0 * i.points_earned / i.points_possible) FILTER (WHERE is_test OR NOT is_dropped), 1)     AS plus_test,
        ROUND(AVG(100.0 * i.points_earned / i.points_possible) FILTER (WHERE NOT is_test), 1)                  AS plus_dropped,
        ROUND(AVG(100.0 * i.points_earned / i.points_possible), 1)                                             AS everyone
    FROM (
        SELECT i.assessment_id, i.points_earned, i.points_possible,
               (i.student_id LIKE 's9%') AS is_test, (e.status = 'dropped') AS is_dropped
        FROM all_items i
        JOIN assessments a ON a.assessment_id = i.assessment_id
        JOIN enrollments e ON e.student_id = i.student_id
        WHERE a.category = 'assignment' AND i.n_ungraded = 0
          AND (e.dropped_at IS NULL OR a.due_at < e.dropped_at)
    ) i
    GROUP BY i.assessment_id ORDER BY i.assessment_id
""")


# ---- Step 8: write grades.csv and grade_items.csv ----
# student_grades: one grade per graded student. item_counted: one row per student x assessment with
# status, lateness, penalty, final points and the dropped-quiz flag (the trace behind every grade).
OUT_DIR = Path(os.environ.get("GRADES_OUT_DIR", Path(__file__).parent))

con.execute("""
    CREATE TEMP VIEW grade_summary AS
    WITH cats AS (
        SELECT student_id,
               MAX(points_earned)   FILTER (WHERE category = 'quiz')       AS quiz_points_earned,
               MAX(points_possible) FILTER (WHERE category = 'quiz')       AS quiz_points_possible,
               MAX(points_earned)   FILTER (WHERE category = 'assignment') AS assignment_points_earned,
               MAX(points_possible) FILTER (WHERE category = 'assignment') AS assignment_points_possible,
               MAX(points_earned)   FILTER (WHERE category = 'midterm')    AS midterm_points_earned,
               MAX(points_possible) FILTER (WHERE category = 'midterm')    AS midterm_points_possible
        FROM category_scores GROUP BY student_id
    ),
    cnt AS (
        SELECT student_id,
               COUNT(*) FILTER (WHERE category = 'quiz' AND counts_toward_grade)  AS quizzes_counted,
               STRING_AGG(assessment_id, ' ') FILTER (WHERE quiz_dropped)         AS quiz_dropped,
               COUNT(*) FILTER (WHERE status = 'counted' AND days_late > 0)        AS items_late,
               COUNT(*) FILTER (WHERE status = 'missing_zero')                     AS items_missing,
               COUNT(*) FILTER (WHERE status = 'excluded_ungraded')                AS items_excluded_ungraded,
               STRING_AGG(assessment_id, ' ') FILTER (WHERE status = 'excluded_ungraded') AS ungraded_items,
               COUNT(*) FILTER (WHERE status = 'upcoming')                         AS items_upcoming
        FROM item_counted GROUP BY student_id
    )
    SELECT
        g.student_id, st.name, e.section,
        ROUND(g.grade, 2)          AS grade,
        ROUND(g.quiz_pct, 2)       AS quiz_pct,
        ROUND(g.assignment_pct, 2) AS assignment_pct,
        ROUND(g.midterm_pct, 2)    AS midterm_pct,
        c.quiz_points_earned, c.quiz_points_possible,
        c.assignment_points_earned, c.assignment_points_possible,
        c.midterm_points_earned, c.midterm_points_possible,
        n.quizzes_counted, n.quiz_dropped, n.items_late, n.items_missing,
        n.items_excluded_ungraded, n.ungraded_items, (n.ungraded_items IS NOT NULL) AS needs_check, n.items_upcoming
    FROM student_grades g
    JOIN students st    ON st.student_id = g.student_id
    JOIN enrollments e  ON e.student_id = g.student_id
    JOIN cats c         ON c.student_id = g.student_id
    JOIN cnt n          ON n.student_id = g.student_id
""")


def student_notes():
    """One short sentence per student saying what was penalised, zeroed, left out or dropped."""
    notes = {}
    rows = con.execute("""
        SELECT student_id, assessment_id, status, days_late, penalty_points, points_possible, quiz_dropped
        FROM item_counted
        WHERE status IN ('missing_zero', 'excluded_ungraded') OR (status = 'counted' AND days_late > 0)
        ORDER BY student_id, due_at
    """).fetchall()
    for sid, aid, status, days, pen, poss, dropped in rows:
        if status == "missing_zero":
            text = f"{aid} missing, counted as 0"
        elif status == "excluded_ungraded":
            text = f"{aid} not fully graded yet, left out, so this grade is provisional"
        else:
            text = f"{aid} {days}d late, -{pen:g} of {poss} pts"
        if dropped:
            text += " (this is the dropped quiz)"
        notes.setdefault(sid, []).append(text)
    for sid, cat in con.execute("SELECT student_id, category FROM category_scores WHERE category_score IS NULL ORDER BY 1, 2").fetchall():
        notes.setdefault(sid, []).append(f"no {cat} counts yet, other weights scaled up to 100%")
    return {sid: "; ".join(parts) for sid, parts in notes.items()}


_notes = student_notes()
_res = con.execute("SELECT * FROM grade_summary ORDER BY student_id")
_columns = [c[0] for c in _res.description]
with open(OUT_DIR / "grades.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f)
    w.writerow(_columns + ["notes"])
    for row in _res.fetchall():
        w.writerow([str(v).lower() if isinstance(v, bool) else v for v in row] + [_notes.get(row[0], "")])

_items_path = (OUT_DIR / "grade_items.csv").as_posix()
con.execute(f"""
    COPY (
        SELECT student_id, assessment_id, category, due_at, submitted_at, status, days_late,
               points_earned, points_possible, penalty_pct, penalty_points, final_points,
               quiz_dropped, counts_toward_grade
        FROM item_counted
        ORDER BY student_id, due_at
    ) TO '{_items_path}' (HEADER, DELIMITER ',')
""")

# Read the files back and check them.
with open(OUT_DIR / "grades.csv", newline="", encoding="utf-8") as f:
    _grades = list(csv.DictReader(f))
with open(OUT_DIR / "grade_items.csv", newline="", encoding="utf-8") as f:
    _items = list(csv.DictReader(f))

_ids = [r["student_id"] for r in _grades]
_n_expected = con.execute("SELECT COUNT(*) FROM in_scope_students").fetchone()[0]
assert len(_ids) == len(set(_ids)) == _n_expected, "grades.csv: one row per graded student"
assert all(0 <= float(r["grade"]) <= 100 for r in _grades), "grades.csv: grade outside 0..100"
assert len(_items) == _n_expected * 11, "grade_items.csv: one row per student x assessment"
assert len({(r["student_id"], r["assessment_id"]) for r in _items}) == len(_items), "grade_items.csv: duplicates"
print("=== wrote grades.csv (" + str(len(_grades)) + " students) and grade_items.csv (" + str(len(_items)) + " rows); read-back checks passed ===")
