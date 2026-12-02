"""Build the student page for one student.

    python student_view.py s1018                  -> writes student_view.md
    python student_view.py s1018 other_name.md    -> writes the page somewhere else

It reads grades.csv and grade_items.csv (run grades.py first) and the gradebook data. Every number on
the page comes from those tables; nothing is typed in by hand. The same code can build a page for any
student ID, but the one submitted is for s1018.
"""
import csv
import math
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import duckdb

HERE = Path(__file__).parent
DB_PATH = HERE / "data" / "gradebook.duckdb"

# How "weak" is defined (written down in professor_view.md and REPORT.md too).
WEAK_BELOW = 0.60      # a topic is weak if the student scored below 60% ...
MIN_POINTS = 8         # ... on at least this many points
THIN_SHARE = 0.5       # fewer questions than this share of the course average per topic (rounded up) is too little evidence

# Questions whose answer key looks wrong. They are counted as scored (whether the key is wrong is the
# professor's call), flagged on the page, and the topic is also shown without them.
SUSPECT_QUESTIONS = {"quiz3_q4": "the answer key (B) is being checked: most of the class chose C"}


def read_csv(name):
    with open(HERE / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def pct(x):
    return f"{100 * x:.1f}%"


def day(ts):
    d = datetime.strptime(str(ts)[:19], "%Y-%m-%d %H:%M:%S")
    return f"{d.day} {d.strftime('%b %Y')}"


def build(student_id):
    grades = {r["student_id"]: r for r in read_csv("grades.csv")}
    if student_id not in grades:
        sys.exit(f"{student_id} has no grade in grades.csv (dropped, test account, or unknown).")
    g = grades[student_id]
    items = [r for r in read_csv("grade_items.csv") if r["student_id"] == student_id]

    con = duckdb.connect(str(DB_PATH), read_only=True)
    con.execute("""CREATE TEMP VIEW cr AS SELECT * FROM responses
                   QUALIFY ROW_NUMBER() OVER (PARTITION BY student_id, question_id ORDER BY graded_at DESC) = 1""")
    graded_ids = list(grades)
    rows = con.execute("""
        SELECT cr.student_id, q.question_id, q.topic, q.points, cr.score, q.assessment_id, q.number,
               q.kind, cr.answer, q.answer_key
        FROM cr JOIN questions q USING (question_id)
        WHERE cr.student_id IN (SELECT UNNEST(?)) AND cr.score IS NOT NULL
    """, [graded_ids]).fetchall()
    titles = dict(con.execute("SELECT assessment_id, title FROM assessments").fetchall())
    due = dict(con.execute("SELECT assessment_id, due_at FROM assessments").fetchall())
    all_topics = [r[0] for r in con.execute("SELECT DISTINCT topic FROM questions ORDER BY topic").fetchall()]
    n_questions = con.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
    THIN_QUESTIONS = math.ceil(round(THIN_SHARE * n_questions / len(all_topics), 9))   # 3 on this course
    q_topics = defaultdict(set)
    for aid, topic in con.execute("SELECT assessment_id, topic FROM questions").fetchall():
        q_topics[aid].add(topic)
    ungraded_q = con.execute("""
        SELECT q.assessment_id, q.question_id FROM cr JOIN questions q USING (question_id)
        WHERE cr.student_id = ? AND cr.score IS NULL ORDER BY q.assessment_id, q.number""", [student_id]).fetchall()

    # Aggregate: per topic (student and class, with and without suspect questions) and per question (class).
    t = defaultdict(lambda: defaultdict(float))
    q_class = defaultdict(lambda: [0.0, 0.0])
    mine = []
    for sid, qid, topic, points, score, aid, num, kind, ans, key in rows:
        q_class[qid][0] += score
        q_class[qid][1] += points
        for who, filt in (("c", True), ("s", sid == student_id)):
            if filt:
                for variant in ("all", "clean"):
                    if variant == "clean" and qid in SUSPECT_QUESTIONS:
                        continue
                    t[topic][f"{who}_pts_{variant}"] += score
                    t[topic][f"{who}_poss_{variant}"] += points
                    if who == "s":
                        t[topic][f"s_nq_{variant}"] += 1
        if sid == student_id:
            mine.append((qid, topic, points, score, aid, num, kind, ans, key))

    topics = []
    for topic in all_topics:
        d = t.get(topic)
        if not d or d["s_poss_all"] == 0:
            topics.append(dict(topic=topic, status="not assessed yet"))
            continue
        s = d["s_pts_all"] / d["s_poss_all"]
        c = d["c_pts_all"] / d["c_poss_all"]
        nq = int(d["s_nq_all"])
        if nq < THIN_QUESTIONS:
            status = "too little evidence"
        elif s < WEAK_BELOW and d["s_poss_all"] >= MIN_POINTS:
            status = "weak"
        else:
            status = "on track"
        topics.append(dict(
            topic=topic, status=status, s=s, c=c, gap=(c - s) if c is not None and s is not None else None,
            s_pts=d["s_pts_all"], s_poss=d["s_poss_all"], c_all=d["c_pts_all"] / d["c_poss_all"], nq=int(d["s_nq_all"]),
            s_all=d["s_pts_all"] / d["s_poss_all"],
            s_clean=(d["s_pts_clean"] / d["s_poss_clean"]) if d["s_poss_clean"] else 0.0, s_pts_clean=d["s_pts_clean"], s_poss_clean=d["s_poss_clean"],
            has_suspect=d["s_poss_all"] != d["s_poss_clean"]))

    weak = sorted([x for x in topics if x["status"] == "weak"], key=lambda x: -x["gap"])
    thin = [x for x in topics if x["status"] == "too little evidence"]
    ok = sorted([x for x in topics if x["status"] == "on track"], key=lambda x: x["s"])
    not_yet = [x for x in topics if x["status"] == "not assessed yet"]

    out = []
    name = con.execute("SELECT name FROM students WHERE student_id = ?", [student_id]).fetchone()[0]
    out.append(f"# Where you stand in CS 115: {name} ({student_id})\n")
    out.append("Based on the course data exported on 20 November 2026, 12:00 UTC. Work due after that is not included yet.\n")

    # --- grade so far
    out.append("## Your grade so far\n")
    prov = g["needs_check"] == "true"
    out.append(f"**{g['grade']}**" + (" (provisional: some of your work is not graded yet, see below)" if prov else "") + "\n")
    out.append("| Part | Score | Weight |\n|---|---|---|")
    out.append(f"| Quizzes (lowest dropped: {g['quiz_dropped'] or 'none'}) | {g['quiz_pct']}% | 30% |")
    out.append(f"| Assignments | {g['assignment_pct']}% | 40% |")
    out.append("| Midterm | " + (f"{g['midterm_pct']}%" if g["midterm_pct"] else "not counted yet") + " | 30% |\n")
    if g["quiz_dropped"]:
        out.append(f"Your lowest quiz ({g['quiz_dropped']}) is dropped from the grade, but it is still used on this page, "
                   "because it shows what you know.\n")

    # --- weak topics
    out.append("## Where to focus first\n")
    out.append(f"A topic is listed here when you scored below {int(WEAK_BELOW * 100)}% on at least {MIN_POINTS} points. "
               "They are ordered by how far you are below the class average on that topic.\n")
    if weak:
        out.append("| Topic | Your score | Class average | Questions |\n|---|---|---|---|")
        for x in weak:
            out.append(f"| {x['topic']} | {pct(x['s'])} | {pct(x['c'])} | {x['nq']} |")
        out.append("")
        for x in weak:
            out.append(f"### {x['topic'].capitalize()}: {pct(x['s'])} against a class average of {pct(x['c'])}\n")
            for qid, topic, points, score, aid, num, kind, ans, key in sorted(mine, key=lambda m: (m[4], m[5])):
                if topic != x["topic"] or score >= points:
                    continue
                cls = q_class[qid][0] / q_class[qid][1]
                if kind == "multiple_choice":
                    line = f"- {aid} question {num}: you answered {ans}, the key is {key} (class got {pct(cls)})"
                else:
                    line = f"- {aid} question {num} (written): {int(score)} of {int(points)} points (class got {pct(cls)})"
                if qid in SUSPECT_QUESTIONS:
                    line += f". Note: {SUSPECT_QUESTIONS[qid]}; it is counted as it stands"
                out.append(line)
            n_missed = sum(1 for m in mine if m[1] == x["topic"] and m[3] < m[2])
            if n_missed == 1:
                out.append("- This score comes from a single missed question, so one more correct answer would change it a lot.")
            if x["has_suspect"]:
                out.append(f"- This topic includes a question whose answer key is being checked. Counted as it stands you scored "
                           f"{pct(x['s_all'])} ({int(x['s_pts'])} of {int(x['s_poss'])} points); if that question is dropped after the "
                           f"check, {pct(x['s_clean'])} ({int(x['s_pts_clean'])} of {int(x['s_poss_clean'])}).")
            out.append("")
    else:
        out.append("No topic is below that line.\n")

    # --- ok, thin, not yet
    out.append("## Topics that look fine, and topics we cannot judge yet\n")
    if ok:
        out.append("| Topic | Your score | Class average | Questions |\n|---|---|---|---|")
        for x in ok:
            out.append(f"| {x['topic']} | {pct(x['s'])} | {pct(x['c'])} | {x['nq']} |")
        out.append("")
    for x in thin:
        out.append(f"- **{x['topic']}**: {int(x['s_pts'])} of {int(x['s_poss'])} points on {x['nq']} question"
                   f"{'s' if x['nq'] != 1 else ''}. That is too little to say how you are doing.")
    for x in not_yet:
        ups = [a for a in sorted(due) if x["topic"] in q_topics[a] and any(i["assessment_id"] == a and i["status"] == "upcoming" for i in items)]
        where = (" It first appears on " + ", ".join(titles[a].split(":")[0] for a in ups) + ".") if ups else ""
        out.append(f"- **{x['topic']}**: no graded questions yet.{where}")
    out.append("")

    # --- waiting
    out.append("## Waiting to be graded\n")
    waiting = [i for i in items if i["status"] == "excluded_ungraded"]
    if waiting:
        for i in waiting:
            what = titles[i["assessment_id"]]
            unq = [q for a, q in ungraded_q if a == i["assessment_id"]]
            extra = f" (question{'s' if len(unq) > 1 else ''} {', '.join(unq)} not graded)" if unq else ""
            out.append(f"- **{what}**, handed in {day(i['submitted_at'])}{extra}. It is not counted as zero: it is left out of your grade until it is graded.")
        out.append("\nYour grade above will change once this is graded.\n")
    else:
        out.append("Nothing. Everything you handed in has been graded.\n")

    # --- coming up
    out.append("## Coming up\n")
    ups = [i for i in items if i["status"] == "upcoming"]
    for i in sorted(ups, key=lambda i: i["due_at"]):
        aid = i["assessment_id"]
        topics_here = sorted(q_topics.get(aid, []))
        about = f" Covers {' and '.join(topics_here)}." if topics_here else ""
        hint = ""
        if not topics_here:
            title_l = titles[aid].lower()
            related = [x["topic"] for x in weak if x["topic"].split()[0][:4] in title_l]
            if related:
                hint = f" Its title points to {' and '.join(related)}, one of your focus topics."
        out.append(f"- **{titles[aid]}**, due {day(i['due_at'])}.{about}{hint}")
    if not ups:
        out.append("Nothing is left.")
    out.append("")

    # --- late / missing
    late = [i for i in items if i["status"] == "counted" and int(i["days_late"]) > 0]
    missing = [i for i in items if i["status"] == "missing_zero"]
    out.append("## Late or missing work\n")
    if not late and not missing:
        out.append("None. Everything due so far was handed in on time.\n")
    for i in late:
        out.append(f"- {titles[i['assessment_id']]} was {i['days_late']} day(s) late, which took off {float(i['penalty_points']):g} points.")
    for i in missing:
        out.append(f"- {titles[i['assessment_id']]} was not handed in and counts as 0.")
    out.append("")
    out.append("---\n")
    out.append("This page is generated from `grades.csv`, `grade_items.csv` and the gradebook export by `student_view.py`. "
               "Scores are shown as points earned over points available. The class average is the average of all graded students on the same questions.")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: python student_view.py <student_id> [output.md]")
    sid = sys.argv[1]
    path = Path(sys.argv[2]) if len(sys.argv) > 2 else HERE / "student_view.md"
    path.write_text(build(sid), encoding="utf-8")
    print(f"wrote {path}")
