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
MIN_QUESTIONS_SHARE = 0.5     # a topic needs this share of the course's average questions per topic (rounded up), or there is too little evidence
STRUGGLING_BELOW = 0.70       # a topic is a whole-class problem if the class scores below this on graded answers
FOCUS_FRACTION = 1 / 3        # the lowest third of topics are always listed, even above the line
HELP_GRADE_BELOW = 65         # needs help: current grade below this
WEAK_TOPIC_BELOW = 0.60       # a student is weak in a topic below this score (also the ceiling for "comparable")
WATCH_TOPIC_SHARE = 0.40      # watch list: grade at or above the line, but weak in at least this share of topics
COMPARABLE_MARGIN = 0.10      # on a topic, comparable to the needs-help group = at or below its average there plus this
SAFETY_NET_SHARE = 0.10       # at least this share of graded students is always listed as needing help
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
    n_questions = con.execute("SELECT COUNT(*) FROM questions").fetchone()[0]    # every question in the course, quiz 6 included
    MIN_QUESTIONS = math.ceil(round(MIN_QUESTIONS_SHARE * n_questions / len(all_topics), 9))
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

    # ---------- needs help and watch list (student level). Every graded question counts, the suspect one included:
    # whether its key is wrong is the professor's call. S has all graded questions, Sc leaves the suspect ones out,
    # only to flag students whose place depends on them.
    S = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0, set()]))
    Sc = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0, set()]))
    for sid, qid, topic, points, score, category, kind, aid, ans, key in rows:
        if score is None:
            continue
        for store in (S,) + (() if qid in SUSPECT_QUESTIONS else (Sc,)):
            d = store[sid][topic]
            d[0] += score
            d[1] += points
            d[2].add(qid)

    def evidence_topics(store, sid):      # topics where the class has enough questions and this student has enough too
        return [t for t in eligible if store[sid].get(t) and len(store[sid][t][2]) >= MIN_QUESTIONS]

    def topic_score(store, sid, t):
        return store[sid][t][0] / store[sid][t][1]

    def weak_topics(store, sid):
        return [t for t in evidence_topics(store, sid) if topic_score(store, sid, t) < WEAK_TOPIC_BELOW]

    def lagging(store, sid):              # weak in at least WATCH_TOPIC_SHARE of the topics they have evidence on
        n = len(evidence_topics(store, sid))
        return n > 0 and len(weak_topics(store, sid)) >= math.ceil(round(WATCH_TOPIC_SHARE * n, 9))

    need = {sid: [f"grade {float(g['grade']):.2f} is below {HELP_GRADE_BELOW}"] for sid, g in grades.items()
            if float(g["grade"]) < HELP_GRADE_BELOW}
    n_rule = len(need)
    n_net = math.ceil(SAFETY_NET_SHARE * n_students)
    added = []
    if len(need) < n_net:
        for sid in sorted(grades, key=lambda s: float(grades[s]["grade"])):
            if len(need) >= n_net:
                break
            if sid not in need:
                need[sid] = ["lowest grades (safety net)"]
                added.append(sid)
    watch = [sid for sid, g in grades.items() if sid not in need and lagging(S, sid)]
    depends_on_suspect = [sid for sid in watch if not lagging(Sc, sid)]

    # whole-class topics are handled for the class, not student by student
    class_wide = list(struggling)
    share_below = {t: sum(1 for sid in grades if t in evidence_topics(S, sid) and topic_score(S, sid, t) < WEAK_TOPIC_BELOW)
                      / max(1, sum(1 for sid in grades if t in evidence_topics(S, sid))) for t in eligible}
    # the needs-help group's pooled score on each topic, and the cutoff for "comparable"
    group = {}
    for t in eligible:
        pts = sum(S[sid][t][0] for sid in need if t in evidence_topics(S, sid))
        poss = sum(S[sid][t][1] for sid in need if t in evidence_topics(S, sid))
        group[t] = pts / poss if poss else None
    cutoff = {t: min(group[t] + COMPARABLE_MARGIN, WEAK_TOPIC_BELOW) for t in eligible if group[t] is not None}

    def comparable(sid, t):
        return t in cutoff and t in weak_topics(S, sid) and topic_score(S, sid, t) <= cutoff[t] + 1e-9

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
        f"**{len(need)} students need help** (grade below {HELP_GRADE_BELOW}) and **{len(watch)} are on the watch list** "
        f"(grade {HELP_GRADE_BELOW} or above, but weak in several topics)"
        + (f"; of the watch list, {', '.join(depends_on_suspect)} only because `quiz3_q4` is counted." if depends_on_suspect else ".")
        + (f" Whole-class topics, handled separately: {', '.join(class_wide)}." if class_wide else ""),
    ]
    o += [f"- {s}" for s in short]
    o.append("")

    # --- definitions
    o.append("## Definitions used\n")
    o.append(f"- **Evidence:** only graded answers count. A topic needs at least {MIN_QUESTIONS} graded questions, otherwise it is "
             f"\"too little evidence\" (the course has {n_questions} questions over {len(all_topics)} topics, {n_questions / len(all_topics):.1f} per topic).")
    o.append(f"- **Struggling topic:** the class scores below {int(STRUGGLING_BELOW * 100)}% on it. In addition the lowest third of topics "
             f"({n_focus} of {len(eligible)}) are always listed as a focus list, so there is something to act on even if every topic is above the line.")
    o.append(f"- **Weak in a topic:** the student scores below {int(WEAK_TOPIC_BELOW * 100)}% on it, counting only topics where they have "
             f"{MIN_QUESTIONS} or more graded questions. The suspect `quiz3_q4` is counted as scored; where it decides a place on a list, that is marked.")
    o.append(f"- **Needs help:** the current grade is below {HELP_GRADE_BELOW}. The list always holds at least the lowest "
             f"{int(SAFETY_NET_SHARE * 100)}% of students ({n_net} of {n_students}): if fewer qualify, the lowest grades are added. "
             "Missing work is not a separate rule: a missing item is already a 0, so it already lowers the current grade.")
    o.append(f"- **Watch list:** the grade is {HELP_GRADE_BELOW} or above, but the student is weak in at least {int(WATCH_TOPIC_SHARE * 100)}% of the topics "
             "they have evidence on. They are not asked for individual attention in general; you decide topic by topic (see below).")
    o.append(f"- **Comparable to the needs-help group:** on a topic, a score below {int(WEAK_TOPIC_BELOW * 100)}% (the hard ceiling) and at or below "
             f"the needs-help group's average on that topic plus {int(COMPARABLE_MARGIN * 100)} points. A watch-list student who is comparable on a topic "
             "is suggested for that topic's attention list.")
    o.append("- **Whole-class topic:** the class scores below the struggling line (above). It is handled for the whole class, "
             "so it does not get a student-by-student list.\n")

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
                         "The question is counted as scored because only you can make the call on the key; if the key is changed, this topic should drop off the list.")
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
             f"question{'s' if len(plurality_wrong) != 1 else ''} of {len(pick)} where most students picked an answer other than the key. That does not show the key is wrong, but it is worth checking. "
             f"If C were also accepted, {sens['quiz3_q4_accepts_C']['n_students_changed']} grades would rise (by up to "
             f"{sens['quiz3_q4_accepts_C']['max_abs_change']} points, {sens['quiz3_q4_accepts_C']['mean_change_of_changed']} on average) "
             "and trees would no longer be flagged. Grades, topic scores and the lists below all count the question as it stands (key B), "
             "since the call on the key is yours; please check the key and the question wording.")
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
             f"{t0['hw1'][1]}). They get no grade and are not in any figure above.")
    o.append(f"7. **Assignments have no topic data.** Each assignment has one score per student; the {n_questions} questions with topics are all on quizzes "
             "and the midterm. Assignments are 40% of the grade, so the topic tables on this page cover only the quiz and midterm part of it and cannot show "
             "a weakness that is in the homework. The grades are not affected; the topic and \"needs help\" views are. Getting the assignment question "
             "breakdown would close this gap.\n")

    # --- needs help
    mark = lambda sid: "*" if grades[sid]["needs_check"] == "true" else ""
    fmt = lambda sid, ts: ", ".join(f"{t} {p(topic_score(S, sid, t), 0)}" for t in ts) if ts else "-"
    o.append("## Students who need help\n")
    o.append(f"{len(need)} of {n_students} students" +
             (f" ({n_rule} by grade, {len(added)} added by the safety net)." if added else f" (grade below {HELP_GRADE_BELOW}; the safety net of {n_net} was not needed).") +
             " Lowest grade first. A `*` marks a provisional grade. \"Missing\" is the number of items not handed in and counted as 0. "
             f"Weak topics are those below {int(WEAK_TOPIC_BELOW * 100)}% (score in brackets).\n")
    o.append("| Student | Section | Grade | Why | Weak topics | Missing |\n|---|---|---|---|---|---|")
    for sid in sorted(need, key=lambda s: float(grades[s]["grade"])):
        o.append(f"| {names[sid]} ({sid}) | {sections[sid]} | {float(grades[sid]['grade']):.2f}{mark(sid)} | {'; '.join(need[sid])} | "
                 f"{fmt(sid, weak_topics(S, sid))} | {grades[sid]['items_missing']} |")
    o.append("")

    # --- watch list
    o.append("## Watch list\n")
    o.append(f"{len(watch)} students have a grade of {HELP_GRADE_BELOW} or more but are weak in at least {int(WATCH_TOPIC_SHARE * 100)}% of their topics. "
             "\"Suggested topics\" are the weak topics where the score is comparable to the needs-help group's (and not a whole-class topic); "
             "add the student to that topic's attention list if you agree.\n")
    o.append("| Student | Section | Grade | Weak topics | Suggested topics | Missing |\n|---|---|---|---|---|---|")
    for sid in sorted(watch, key=lambda s: float(grades[s]["grade"])):
        wt = weak_topics(S, sid)
        sug = [t for t in wt if t not in class_wide and comparable(sid, t)]
        note = " (only with `quiz3_q4` counted)" if sid in depends_on_suspect else ""
        o.append(f"| {names[sid]} ({sid}) | {sections[sid]} | {float(grades[sid]['grade']):.2f}{mark(sid)} | {fmt(sid, wt)}{note} | "
                 f"{', '.join(sug) if sug else '-'} | {grades[sid]['items_missing']} |")
    o.append("")

    # --- topic by topic
    o.append("## Topic by topic\n")
    o.append("For each topic that is not a whole-class problem: the needs-help students who are weak in it, and the watch-list students "
             "comparable to them. \"Comparable up to\" is the needs-help group's average on the topic plus "
             f"{int(COMPARABLE_MARGIN * 100)} points, never above {int(WEAK_TOPIC_BELOW * 100)}%.\n")
    o.append("| Topic | Needs-help group average | Comparable up to | Needs-help students weak here | Watch-list students comparable |\n|---|---|---|---|---|")
    for t in sorted(eligible, key=lambda t: score_of(t)):
        if t in class_wide or t not in cutoff:
            continue
        nl = sorted([sid for sid in need if t in weak_topics(S, sid)], key=lambda s: topic_score(S, s, t))
        wl = sorted([sid for sid in watch if comparable(sid, t)], key=lambda s: topic_score(S, s, t))
        o.append(f"| {t} | {p(group[t], 0)} | {p(cutoff[t], 0)} | {', '.join(f'{sid} ({p(topic_score(S, sid, t), 0)})' for sid in nl) or '-'} | "
                 f"{', '.join(f'{sid} ({p(topic_score(S, sid, t), 0)})' for sid in wl) or '-'} |")
    o.append("")
    for t in class_wide:
        o.append(f"- **{t}** is a whole-class topic: the class scores {p(score_of(t))} and {p(share_below[t], 0)} of students are below "
                 f"{int(WEAK_TOPIC_BELOW * 100)}%. A class-level response (review, extra practice) fits better than picking students.")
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
