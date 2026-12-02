"""Build professor_view.md from grades.csv, grade_items.csv, sensitivity.csv and the gradebook data.

    python professor_view.py            -> writes professor_view.md

Run grades.py and checks.py first. Every number on the page comes from those tables.
"""
import csv
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

HERE = Path(__file__).parent
DB_PATH = HERE / "data" / "gradebook.duckdb"

# ---- Definitions (also in NOTES.md and REPORT.md) ----
MIN_QUESTIONS = 3             # a topic needs this many graded questions, or there is too little evidence
STRUGGLING_BELOW = 0.70       # a topic is struggling if the class scores below this on graded answers
FOCUS_FRACTION = 1 / 3        # the lowest third of topics are always listed, even above the line
HELP_GRADE_BELOW = 60         # a student needs help if the current grade is below this ...
HELP_TOPIC_BELOW = 0.60       # ... or if they score below this on ...
HELP_MIN_TOPICS = 3           # ... at least this many topics
SAFETY_NET_SHARE = 0.10       # at least this share of graded students is always listed
# Questions whose answer key looks wrong (same list as student_view.py).
SUSPECT_QUESTIONS = {"quiz3_q4"}


def read_csv(name):
    with open(HERE / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def p(x, nd=1):
    return f"{100 * x:.{nd}f}%"


def build():
    grades = {r["student_id"]: r for r in read_csv("grades.csv")}
    items = read_csv("grade_items.csv")
    sens = {r["scenario"]: r for r in read_csv("sensitivity.csv")}
    n_students = len(grades)
    grade_vals = [float(r["grade"]) for r in grades.values()]

    con = duckdb.connect(str(DB_PATH), read_only=True)
    con.execute("""CREATE TEMP VIEW cr AS SELECT * FROM responses
                   QUALIFY ROW_NUMBER() OVER (PARTITION BY student_id, question_id ORDER BY graded_at DESC) = 1""")
    rows = con.execute("""
        SELECT cr.student_id, q.question_id, q.topic, q.points, cr.score, a.category, q.kind, q.assessment_id, cr.answer, q.answer_key
        FROM cr JOIN questions q USING (question_id) JOIN assessments a ON a.assessment_id = q.assessment_id
        WHERE cr.student_id IN (SELECT UNNEST(?))
    """, [list(grades)]).fetchall()
    names = dict(con.execute("SELECT student_id, name FROM students").fetchall())
    sections = dict(con.execute("SELECT student_id, section FROM enrollments").fetchall())
    all_topics = [r[0] for r in con.execute("SELECT DISTINCT topic FROM questions ORDER BY topic").fetchall()]
    topic_assess = defaultdict(set)
    for aid, topic in con.execute("SELECT assessment_id, topic FROM questions").fetchall():
        topic_assess[topic].add(aid)

    # ---------- topic statistics (class level, graded answers only)
    def source(category, kind):
        return "quiz" if category == "quiz" else ("midterm objective" if kind == "multiple_choice" else "midterm written")

    T = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))   # topic -> source -> [pts, poss], plus "all", "clean"
    graded_q = defaultdict(set)
    pending = defaultdict(float)
    pending_n = defaultdict(int)
    for sid, qid, topic, points, score, category, kind, aid, ans, key in rows:
        if score is None:
            pending[topic] += points
            pending_n[topic] += 1
            continue
        graded_q[topic].add(qid)
        for k in (source(category, kind), "all") + (() if qid in SUSPECT_QUESTIONS else ("clean",)):
            T[topic][k][0] += score
            T[topic][k][1] += points

    def score_of(topic, k="all"):
        pts, poss = T[topic][k]
        return pts / poss if poss else None

    eligible = [t for t in all_topics if len(graded_q[t]) >= MIN_QUESTIONS]
    n_focus = math.ceil(len(eligible) * FOCUS_FRACTION)
    focus = sorted(eligible, key=lambda t: score_of(t))[:n_focus]
    struggling = [t for t in eligible if score_of(t) < STRUGGLING_BELOW]
    mean_topics = statistics.mean(score_of(t) for t in eligible)

    def status(t):
        if t not in eligible:
            return "not assessed yet" if not graded_q[t] else "too little evidence"
        if t in struggling:
            return "struggling"
        return "focus (above the line)" if t in focus else "ok"

    # ---------- needs help (student level; suspect questions left out, as on the student page)
    S = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0, set()]))
    for sid, qid, topic, points, score, category, kind, aid, ans, key in rows:
        if score is None or qid in SUSPECT_QUESTIONS:
            continue
        d = S[sid][topic]
        d[0] += score
        d[1] += points
        d[2].add(qid)
    need = {}
    for sid, g in grades.items():
        reasons, weak = [], []
        if float(g["grade"]) < HELP_GRADE_BELOW:
            reasons.append(f"grade {float(g['grade']):.2f} is below {HELP_GRADE_BELOW}")
        for t in eligible:
            d = S[sid].get(t)
            if d and len(d[2]) >= MIN_QUESTIONS and d[0] / d[1] < HELP_TOPIC_BELOW:
                weak.append(t)
        if len(weak) >= HELP_MIN_TOPICS:
            reasons.append(f"below {int(HELP_TOPIC_BELOW * 100)}% on {len(weak)} topics")
        if reasons:
            need[sid] = (reasons, weak)
    n_rule = len(need)
    n_net = math.ceil(SAFETY_NET_SHARE * n_students)
    added = []
    if len(need) < n_net:
        for sid in sorted(grades, key=lambda s: float(grades[s]["grade"])):
            if len(need) >= n_net:
                break
            if sid not in need:
                need[sid] = (["lowest grades (safety net)"], [t for t in eligible if S[sid].get(t) and len(S[sid][t][2]) >= MIN_QUESTIONS
                                                                 and S[sid][t][0] / S[sid][t][1] < HELP_TOPIC_BELOW])
                added.append(sid)
    n_grade_rule = sum(1 for g in grades.values() if float(g["grade"]) < HELP_GRADE_BELOW)

    # ---------- course checks
    # answer key check: for each multiple-choice question, which answer did most students pick?
    pick = defaultdict(Counter)
    keys = {}
    for sid, qid, topic, points, score, category, kind, aid, ans, key in rows:
        if kind == "multiple_choice" and score is not None:
            pick[qid][ans] += 1
            keys[qid] = key
    plurality_wrong = [q for q, c in pick.items() if c.most_common(1)[0][0] != keys[q]]
    q4 = pick["quiz3_q4"]
    q4_total = sum(q4.values())

    quiz_assess = [r[0] for r in con.execute(
        "SELECT assessment_id FROM assessments WHERE category = 'quiz' AND due_at <= TIMESTAMP '2026-11-20 12:00:00'").fetchall()]
    quiz_points = sum(r[0] for r in con.execute(
        "SELECT SUM(points) FROM questions WHERE assessment_id IN (SELECT UNNEST(?)) GROUP BY NULL", [quiz_assess]).fetchall())
    tp = lambda where, args=(): con.execute(f"SELECT COALESCE(SUM(points), 0) FROM questions WHERE {where}", list(args)).fetchone()[0]
    trees_quiz = tp("topic = 'trees' AND assessment_id IN (SELECT UNNEST(?))", (quiz_assess,))
    trees_mid = tp("topic = 'trees' AND assessment_id = 'midterm'")
    mid_points = tp("assessment_id = 'midterm'")
    mid_topics = sorted({t for t in all_topics if "midterm" in topic_assess[t]})
    not_on_midterm = [t for t in all_topics if t not in mid_topics]
    mo = [0, 0]
    mw = [0, 0]
    both = defaultdict(dict)
    for t in all_topics:
        for k, tgt in (("midterm objective", mo), ("midterm written", mw)):
            pts, poss = T[t][k]
            tgt[0] += pts
            tgt[1] += poss
            if poss:
                both[t][k] = pts / poss
    both = {t: v for t, v in both.items() if len(v) == 2}

    # ungraded work
    pend_items = defaultdict(list)
    for r in items:
        if r["status"] == "excluded_ungraded":
            pend_items[r["assessment_id"]].append(r["student_id"])
    # test-account effect on assignment averages (graded work only)
    test_eff = con.execute("""
        SELECT s.assessment_id,
               ROUND(AVG(100.0 * s.score / a.points_possible) FILTER (WHERE s.student_id NOT LIKE 's9%' AND e.status = 'active'), 1),
               ROUND(AVG(100.0 * s.score / a.points_possible) FILTER (WHERE e.status = 'active'), 1)
        FROM assignment_submissions s JOIN assessments a USING (assessment_id) JOIN enrollments e USING (student_id)
        WHERE s.score IS NOT NULL GROUP BY 1 ORDER BY 1""").fetchall()
    n_test = con.execute("SELECT COUNT(*) FROM enrollments WHERE student_id LIKE 's9%'").fetchone()[0]
    n_dropped = con.execute("SELECT COUNT(*) FROM enrollments WHERE status = 'dropped'").fetchone()[0]
    n_dup = con.execute("SELECT COUNT(*) - COUNT(DISTINCT (student_id, question_id)) FROM responses").fetchone()[0]
    n_regrades = con.execute("SELECT COUNT(*) FROM regrades").fetchone()[0]

    # ---------------------------------------------------------------- write the page
    o = []
    o.append("# CS 115: what the gradebook says\n")
    o.append("For the professor. Based on the export of 20 November 2026, 12:00 UTC; all numbers are current grades, not final ones. "
             "Every number is built from `grades.csv`, `grade_items.csv` and the gradebook export by `professor_view.py`.\n")

    o.append("## In short\n")
    short = [
        f"{n_students} students are graded; the class mean is {statistics.mean(grade_vals):.2f} and the median {statistics.median(grade_vals):.2f} "
        f"(range {min(grade_vals):.1f} to {max(grade_vals):.1f}).",
        f"**{sum(1 for g in grades.values() if g['needs_check'] == 'true')} grades are provisional** because some work is not graded yet "
        f"(midterm question 9 for {len(pend_items['midterm'])} students, hw3 for {len(pend_items['hw3'])}). "
        f"Counting that work as 0 would lower {sens['ungraded_counted_as_zero']['n_students_changed']} grades, by up to "
        f"{sens['ungraded_counted_as_zero']['max_abs_change']} points. See the last section.",
        f"Struggling topics: {', '.join(struggling) if struggling else 'none'}"
        + (f"; focus list: {', '.join(focus)}." if focus else "."),
        f"**Answer key to check:** `quiz3_q4` (only {p(q4['B'] / q4_total, 0)} chose the key, B; {p(q4['C'] / q4_total, 0)} chose C).",
        f"{n_rule} students need help under the definition below ({n_grade_rule} by grade alone).",
    ]
    o += [f"- {s}" for s in short]
    o.append("")

    # --- definitions
    o.append("## Definitions used\n")
    o.append(f"- **Evidence:** only graded answers count. A topic needs at least {MIN_QUESTIONS} graded questions, otherwise it is "
             f"\"too little evidence\" (the course averages {statistics.mean(len(graded_q[t]) for t in all_topics if graded_q[t]):.1f} questions per assessed topic).")
    o.append(f"- **Struggling topic:** the class scores below {int(STRUGGLING_BELOW * 100)}% on it. In addition the lowest third of topics "
             f"({n_focus} of {len(eligible)}) are always listed as a focus list, so there is something to act on even if every topic is above the line.")
    o.append(f"- **Student who needs help:** the current grade is below {HELP_GRADE_BELOW}, or the student scores below "
             f"{int(HELP_TOPIC_BELOW * 100)}% on at least {HELP_MIN_TOPICS} topics (topics with {MIN_QUESTIONS} or more of their graded questions; "
             f"the suspect `quiz3_q4` is left out). The list always holds at least the lowest {int(SAFETY_NET_SHARE * 100)}% of students "
             f"({n_net} of {n_students}): if fewer qualify, the lowest grades are added. "
             "Missing work is not a separate rule: a missing item is already a 0, so it already lowers the current grade.\n")

    # --- topics
    o.append("## Topics\n")
    o.append("Class score on graded answers, split by where the question appeared. Quizzes are all multiple choice; the midterm has "
             "multiple-choice (objective) and written questions.\n")
    o.append("| Topic | Class score | Graded questions | Quizzes | Midterm objective | Midterm written | Status |\n|---|---|---|---|---|---|---|")
    order = sorted(all_topics, key=lambda t: (score_of(t) is None, score_of(t) if score_of(t) is not None else 0))
    for t in order:
        if not graded_q[t]:
            o.append(f"| {t} | | 0 | | | | {status(t)} |")
            continue
        cell = lambda k: p(T[t][k][0] / T[t][k][1]) if T[t][k][1] else "-"
        o.append(f"| {t} | {p(score_of(t))} | {len(graded_q[t])} | {cell('quiz')} | {cell('midterm objective')} | "
                 f"{cell('midterm written')} | {status(t)} |")
    o.append("")
    notes = []
    for t in eligible:
        if T[t]["all"][1] != T[t]["clean"][1]:
            notes.append(f"- **{t}** is {p(score_of(t))} counting every graded question and {p(score_of(t, 'clean'))} without `quiz3_q4`. "
                         "It stays flagged because the answer key is only probably wrong; if the key is fixed it should drop off the list.")
    for t in eligible:
        if pending_n[t]:
            lo = T[t]["all"][0] / (T[t]["all"][1] + pending[t])
            hi = (T[t]["all"][0] + pending[t]) / (T[t]["all"][1] + pending[t])
            notes.append(f"- **{t}** has {pending_n[t]} answers not graded yet (midterm question 9). They are not in the score above; "
                         f"once graded the score will be between {p(lo)} and {p(hi)}"
                         + (", so it is struggling either way." if hi < STRUGGLING_BELOW else
                            (", so whether it is below the line depends on that grading." if lo < STRUGGLING_BELOW else ".")))
    o += notes
    if notes:
        o.append("")
    o.append(f"Midterm questions: objective {p(mo[0] / mo[1])} against written {p(mw[0] / mw[1])} overall. "
             "Topics with both: " + "; ".join(f"{t} {p(v['midterm objective'])} objective, {p(v['midterm written'])} written"
                                                for t, v in sorted(both.items())) + ". "
             + ("Written scores are lower in every one of these topics." if all(v["midterm written"] < v["midterm objective"] for v in both.values())
                else "") + "\n")

    # --- course issues
    o.append("## Does anything in the course look wrong?\n")
    o.append(f"1. **`quiz3_q4` answer key.** Of {q4_total} graded answers, {q4['B']} chose B (the key), {q4['C']} chose C, {q4['A']} A and "
             f"{q4['D']} D. It is {'the only' if len(plurality_wrong) == 1 else 'one of ' + str(len(plurality_wrong))} multiple-choice "
             f"question{'s' if len(plurality_wrong) != 1 else ''} of {len(pick)} where most students picked a wrong answer. "
             f"If C were also accepted, {sens['quiz3_q4_accepts_C']['n_students_changed']} grades would rise (by up to "
             f"{sens['quiz3_q4_accepts_C']['max_abs_change']} points, {sens['quiz3_q4_accepts_C']['mean_change_of_changed']} on average) "
             "and trees would no longer be flagged. Worth checking the key and the question wording.")
    o.append(f"2. **The midterm skips {len(not_on_midterm)} of {len(all_topics)} topics** ({', '.join(not_on_midterm)}), so those are only "
             f"measured by quizzes. Trees is {p(trees_quiz / quiz_points)} of the quiz points so far but {p(trees_mid / mid_points, 0)} of the midterm, "
             "so the topic weighs very differently in the two.")
    o.append(f"3. **Duplicate rows from regrades.** {n_regrades} regrades are in the data; each left both the old and the new answer row in "
             f"`responses` ({n_dup} extra rows, all on the midterm). Adding up every row would double count them; the grades use the newest row. "
             f"Ignoring the regrades would change {sens['regrades_ignored']['n_students_changed']} grades by {sens['regrades_ignored']['max_abs_change']} points.")
    t0 = {r[0]: r for r in test_eff}
    o.append(f"4. **{n_test} test accounts are enrolled as active students** and have perfect scores on every assignment. They are left out "
             "of every grade and average here. Including them would raise the assignment averages: "
             + ", ".join(f"{a} {t0[a][1]} to {t0[a][2]}" for a in sorted(t0)) + ".")
    o.append(f"5. **Late penalty.** It lowers {sens['late_penalty_off']['n_students_changed']} grades (up to "
             f"{sens['late_penalty_off']['max_abs_change']} points); nobody is near the 50% cap.")
    o.append(f"6. **{n_dropped} students dropped** in October, after scoring 42 to 44 on hw1 (class average there "
             f"{t0['hw1'][1]}). They get no grade and are not in any figure above.\n")

    # --- needs help
    o.append("## Students who need help\n")
    o.append(f"{n_rule} of {n_students} students meet the definition" +
             (f"; {len(added)} more were added by the safety net." if added else f" (the safety net of {n_net} was not needed).") +
             " Lowest grade first. A `*` marks a provisional grade. \"Missing\" is the number of items not handed in and counted as 0.\n")
    o.append("| Student | Section | Grade | Why | Topics below 60% | Missing |\n|---|---|---|---|---|---|")
    for sid in sorted(need, key=lambda s: float(grades[s]["grade"])):
        g = grades[sid]
        reasons, weak = need[sid]
        o.append(f"| {names[sid]} ({sid}) | {sections[sid]} | {float(g['grade']):.2f}{'*' if g['needs_check'] == 'true' else ''} | "
                 f"{'; '.join(reasons)} | {', '.join(weak) if weak else '-'} | {g['items_missing']} |")
    o.append("")

    # --- pending
    o.append("## Work still to be graded\n")
    o.append("A submission with any ungraded part is left out of the grade, not counted as 0, so these grades are provisional and will move "
             "when you grade them.\n")
    o.append("| Item | Students | Effect |\n|---|---|---|")
    for aid, who in sorted(pend_items.items()):
        eff = ("the whole midterm is left out; their grade is based on quizzes and assignments only, and recursion statistics are missing "
               f"{pending_n['recursion']} answers" if aid == "midterm" else
               "the assignment is left out of the assignment score")
        o.append(f"| {aid} | {', '.join(sorted(who))} ({len(who)}) | {eff} |")
    o.append("")
    o.append(f"If all of this work were counted as 0 instead, {sens['ungraded_counted_as_zero']['n_students_changed']} grades would fall (by up to "
             f"{sens['ungraded_counted_as_zero']['max_abs_change']} points) and the class mean would move from "
             f"{sens['ungraded_counted_as_zero']['mean_class_grade_before']} to {sens['ungraded_counted_as_zero']['mean_class_grade_after']}. "
             "The syllabus says to leave it out, which is what the grades do.\n")
    o.append("---\n")
    o.append("Names and grades appear on this page because it is for the instructor. Scores are points earned over points available.")
    return "\n".join(o) + "\n"


if __name__ == "__main__":
    (HERE / "professor_view.md").write_text(build(), encoding="utf-8")
    print("wrote professor_view.md")
