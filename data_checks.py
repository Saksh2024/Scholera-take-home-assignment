"""One-shot data quality scan. Run:  python data_checks.py

Each check prints OK (no rows) or FLAG (n rows, first few shown).
INFO checks always print their rows. Nothing here changes the data.
"""
import duckdb
from pathlib import Path

DB_PATH = Path(__file__).parent / "data" / "gradebook.duckdb"
con = duckdb.connect(str(DB_PATH), read_only=True)

EXPORT = "TIMESTAMP '2026-11-20 12:00:00'"
FLAG_LIMIT = 25   # FLAG checks show at most this many rows; INFO checks show all


def check(name, sql, info=False):
    res = con.execute(sql)
    cols = [c[0] for c in res.description]
    rows = res.fetchall()
    if info:
        tag = "INFO"
    else:
        tag = "OK" if not rows else f"FLAG ({len(rows)} rows)"
    print(f"\n[{tag}] {name}")
    if rows:
        print("   ", cols)
        shown = rows if info else rows[:FLAG_LIMIT]
        for r in shown:
            print("   ", r)
        if len(shown) < len(rows):
            print(f"    ... {len(rows) - len(shown)} more")


print("=" * 70, "\nPEOPLE AND ENROLLMENT\n" + "=" * 70)

check("Enrollments by section and status", """
    SELECT section, status, COUNT(*) AS n
    FROM enrollments GROUP BY ALL ORDER BY 1, 2""", info=True)

check("Test / non-student accounts (id s9%, or email not @students.northfield.edu)", """
    SELECT s.student_id, s.name, s.email, e.section, e.status
    FROM students s LEFT JOIN enrollments e USING (student_id)
    WHERE s.student_id LIKE 's9%' OR s.email NOT LIKE '%@students.northfield.edu'""")

check("Students without an enrollment, or enrollments without a student", """
    SELECT 'student, no enrollment' AS problem, student_id FROM students
      WHERE student_id NOT IN (SELECT student_id FROM enrollments)
    UNION ALL
    SELECT 'enrollment, no student', student_id FROM enrollments
      WHERE student_id NOT IN (SELECT student_id FROM students)""")

check("Duplicate student rows (same id or same email)", """
    SELECT student_id, email, COUNT(*) AS n FROM students
    GROUP BY ALL HAVING COUNT(*) > 1""")

check("Dropped students: dropped_at missing, or active students with a dropped_at", """
    SELECT * FROM enrollments
    WHERE (status = 'dropped' AND dropped_at IS NULL)
       OR (status = 'active' AND dropped_at IS NOT NULL)""")

check("Dropped students: work submitted AFTER dropped_at", """
    SELECT e.student_id, e.dropped_at, 'response' AS kind, MIN(r.submitted_at) AS first_after
    FROM enrollments e JOIN responses r USING (student_id)
    WHERE e.status = 'dropped' AND r.submitted_at > e.dropped_at GROUP BY ALL
    UNION ALL
    SELECT e.student_id, e.dropped_at, 'assignment', MIN(s.submitted_at)
    FROM enrollments e JOIN assignment_submissions s USING (student_id)
    WHERE e.status = 'dropped' AND s.submitted_at > e.dropped_at GROUP BY ALL""")

check("Dropped students: what they did before dropping", """
    SELECT e.student_id, e.dropped_at,
           (SELECT COUNT(DISTINCT q.assessment_id) FROM responses r
              JOIN questions q USING (question_id) WHERE r.student_id = e.student_id) AS quiz_midterm_items,
           (SELECT COUNT(*) FROM assignment_submissions s
              WHERE s.student_id = e.student_id) AS assignments
    FROM enrollments e WHERE e.status = 'dropped'""", info=True)

check("Work submitted before the student enrolled", """
    SELECT r.student_id, e.enrolled_at, MIN(r.submitted_at) AS first_work
    FROM responses r JOIN enrollments e USING (student_id)
    WHERE r.submitted_at < e.enrolled_at GROUP BY ALL
    UNION ALL
    SELECT s.student_id, e.enrolled_at, MIN(s.submitted_at)
    FROM assignment_submissions s JOIN enrollments e USING (student_id)
    WHERE s.submitted_at < e.enrolled_at GROUP BY ALL""")

print("\n" + "=" * 70, "\nDUPLICATES AND BROKEN LINKS\n" + "=" * 70)

check("Duplicate responses (same student + question)", """
    SELECT student_id, question_id, COUNT(*) AS n_rows,
           STRING_AGG(CAST(score AS VARCHAR) || '@' || CAST(graded_at AS VARCHAR), ' | '
                      ORDER BY graded_at) AS score_at_graded_at
    FROM responses GROUP BY student_id, question_id HAVING COUNT(*) > 1
    ORDER BY 1, 2""")

check("Duplicate assignment submissions (same student + assignment)", """
    SELECT student_id, assessment_id, COUNT(*) AS n FROM assignment_submissions
    GROUP BY ALL HAVING COUNT(*) > 1""")

check("Responses pointing at an unknown question or student", """
    SELECT response_id, student_id, question_id FROM responses
    WHERE question_id NOT IN (SELECT question_id FROM questions)
       OR student_id NOT IN (SELECT student_id FROM students)""")

check("Submissions pointing at an unknown assessment or student", """
    SELECT submission_id, student_id, assessment_id FROM assignment_submissions
    WHERE assessment_id NOT IN (SELECT assessment_id FROM assessments)
       OR student_id NOT IN (SELECT student_id FROM students)""")

check("Regrades: do they match the responses table? (rows in responses, latest score vs new_score)", """
    SELECT g.regrade_id, g.student_id, g.question_id, g.old_score, g.new_score,
           COUNT(r.response_id) AS n_response_rows,
           MAX_BY(r.score, r.graded_at) AS latest_score_in_responses
    FROM regrades g LEFT JOIN responses r USING (student_id, question_id)
    GROUP BY g.regrade_id, g.student_id, g.question_id, g.old_score, g.new_score
    ORDER BY g.regrade_id""", info=True)

print("\n" + "=" * 70, "\nSCORES AND GRADING STATE\n" + "=" * 70)

check("Scores above points possible, or negative", """
    SELECT 'response' AS kind, r.response_id AS id, r.student_id, r.score, q.points AS max_points
    FROM responses r JOIN questions q USING (question_id)
    WHERE r.score > q.points OR r.score < 0
    UNION ALL
    SELECT 'assignment', s.submission_id, s.student_id, s.score, a.points_possible
    FROM assignment_submissions s JOIN assessments a USING (assessment_id)
    WHERE s.score > a.points_possible OR s.score < 0""")

check("score and graded_at disagree (one empty, one filled)", """
    SELECT 'response' AS kind, response_id AS id, student_id, score, graded_at FROM responses
    WHERE (score IS NULL) <> (graded_at IS NULL)
    UNION ALL
    SELECT 'assignment', submission_id, student_id, score, graded_at FROM assignment_submissions
    WHERE (score IS NULL) <> (graded_at IS NULL)""")

check("Graded before it was submitted", """
    SELECT 'response' AS kind, response_id AS id, student_id, submitted_at, graded_at FROM responses
    WHERE graded_at < submitted_at
    UNION ALL
    SELECT 'assignment', submission_id, student_id, submitted_at, graded_at
    FROM assignment_submissions WHERE graded_at < submitted_at""")

check("Anything submitted or graded after the export time", f"""
    SELECT 'response' AS kind, response_id AS id, student_id, submitted_at, graded_at FROM responses
    WHERE submitted_at > {EXPORT} OR graded_at > {EXPORT}
    UNION ALL
    SELECT 'assignment', submission_id, student_id, submitted_at, graded_at
    FROM assignment_submissions WHERE submitted_at > {EXPORT} OR graded_at > {EXPORT}""")

check("NOT GRADED YET: quiz/midterm answers with no score (by question)", """
    SELECT r.question_id, q.kind, COUNT(*) AS n_ungraded,
           STRING_AGG(r.student_id, ', ' ORDER BY r.student_id) AS students
    FROM responses r JOIN questions q USING (question_id)
    WHERE r.score IS NULL GROUP BY ALL ORDER BY 1""", info=True)

check("NOT GRADED YET: assignment submissions with no score (by assignment)", """
    SELECT assessment_id, COUNT(*) AS n_ungraded,
           STRING_AGG(student_id, ', ' ORDER BY student_id) AS students
    FROM assignment_submissions WHERE score IS NULL GROUP BY ALL ORDER BY 1""", info=True)

check("Multiple choice: score does not match answer vs answer_key", """
    SELECT r.response_id, r.student_id, r.question_id, r.answer, q.answer_key, r.score, q.points
    FROM responses r JOIN questions q USING (question_id)
    WHERE q.kind = 'multiple_choice' AND r.score IS NOT NULL
      AND ((r.answer = q.answer_key AND r.score <> q.points)
        OR (r.answer <> q.answer_key AND r.score <> 0))""")

check("Multiple choice: most common answer differs from the answer key (possible wrong key)", """
    WITH d AS (
        SELECT question_id, answer, COUNT(*) AS n,
               ROW_NUMBER() OVER (PARTITION BY question_id ORDER BY COUNT(*) DESC) AS rk,
               SUM(COUNT(*)) OVER (PARTITION BY question_id) AS total
        FROM responses GROUP BY question_id, answer)
    SELECT d.question_id, q.topic, q.answer_key, d.answer AS most_common, d.n, d.total
    FROM d JOIN questions q USING (question_id)
    WHERE d.rk = 1 AND q.kind = 'multiple_choice' AND d.answer <> q.answer_key""")

check("Lowest-scoring questions (share of points earned)", """
    SELECT q.question_id, q.topic, q.kind, COUNT(r.score) AS n_graded,
           ROUND(SUM(r.score) * 1.0 / (COUNT(r.score) * ANY_VALUE(q.points)), 2) AS pct_earned
    FROM questions q JOIN responses r USING (question_id)
    WHERE r.score IS NOT NULL GROUP BY q.question_id, q.topic, q.kind
    ORDER BY pct_earned LIMIT 6""", info=True)

print("\n" + "=" * 70, "\nMISSING, PARTIAL AND LATE WORK\n" + "=" * 70)

check("Partial sittings (answered fewer questions than the quiz has)", """
    SELECT r.student_id, q.assessment_id, COUNT(DISTINCT r.question_id) AS answered,
           (SELECT COUNT(*) FROM questions q2 WHERE q2.assessment_id = q.assessment_id) AS total
    FROM responses r JOIN questions q USING (question_id)
    GROUP BY r.student_id, q.assessment_id HAVING answered < total""")

check("Sittings with more than one submitted_at", """
    SELECT r.student_id, q.assessment_id, COUNT(DISTINCT r.submitted_at) AS n_times
    FROM responses r JOIN questions q USING (question_id)
    GROUP BY ALL HAVING COUNT(DISTINCT r.submitted_at) > 1""")

check("MISSING quiz/midterm: expected students with no responses, item already due "
      "(dropped students listed only if they dropped AFTER the due date)", f"""
    SELECT a.assessment_id, e.student_id, e.status, a.due_at, e.dropped_at
    FROM assessments a JOIN enrollments e ON TRUE
    WHERE a.category <> 'assignment' AND a.due_at < {EXPORT}
      AND e.student_id NOT LIKE 's9%'
      AND (e.status = 'active' OR a.due_at < e.dropped_at)
      AND NOT EXISTS (SELECT 1 FROM responses r JOIN questions q USING (question_id)
                      WHERE r.student_id = e.student_id AND q.assessment_id = a.assessment_id)
    ORDER BY 1, 2""")

check("MISSING assignment: expected students with no submission, item already due "
      "(dropped students listed only if they dropped AFTER the due date)", f"""
    SELECT a.assessment_id, e.student_id, e.status, a.due_at, e.dropped_at
    FROM assessments a JOIN enrollments e ON TRUE
    WHERE a.category = 'assignment' AND a.due_at < {EXPORT}
      AND e.student_id NOT LIKE 's9%'
      AND (e.status = 'active' OR a.due_at < e.dropped_at)
      AND NOT EXISTS (SELECT 1 FROM assignment_submissions s
                      WHERE s.student_id = e.student_id AND s.assessment_id = a.assessment_id)
    ORDER BY 1, 2""")

check("LATE quiz/midterm sittings (non-test students): days late", """
    SELECT q.assessment_id, r.student_id,
           CAST(CEIL(EXTRACT(EPOCH FROM (MIN(r.submitted_at) - ANY_VALUE(a.due_at))) / 86400) AS INTEGER) AS days_late
    FROM responses r JOIN questions q USING (question_id) JOIN assessments a USING (assessment_id)
    WHERE r.student_id NOT LIKE 's9%'
    GROUP BY q.assessment_id, r.student_id
    HAVING MIN(r.submitted_at) > ANY_VALUE(a.due_at)
    ORDER BY 1, 3 DESC""", info=True)

check("LATE assignments (non-test students): days late", """
    SELECT s.assessment_id, s.student_id,
           CAST(CEIL(EXTRACT(EPOCH FROM (s.submitted_at - a.due_at)) / 86400) AS INTEGER) AS days_late
    FROM assignment_submissions s JOIN assessments a USING (assessment_id)
    WHERE s.submitted_at > a.due_at AND s.student_id NOT LIKE 's9%'
    ORDER BY 1, 3 DESC""", info=True)

check("Items with more than 5 days late (past the penalty cap)", """
    SELECT s.assessment_id, s.student_id, s.submitted_at, a.due_at
    FROM assignment_submissions s JOIN assessments a USING (assessment_id)
    WHERE s.submitted_at > a.due_at + INTERVAL 5 DAY
    UNION ALL
    SELECT q.assessment_id, r.student_id, MIN(r.submitted_at), ANY_VALUE(a.due_at)
    FROM responses r JOIN questions q USING (question_id) JOIN assessments a USING (assessment_id)
    GROUP BY q.assessment_id, r.student_id
    HAVING MIN(r.submitted_at) > ANY_VALUE(a.due_at) + INTERVAL 5 DAY""")

print("\nDone.")
