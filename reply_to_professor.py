"""Build reply_to_professor.md and ranked_list.csv from grades.csv, grade_items.csv, sensitivity.csv and the gradebook data.

    python reply_to_professor.py

Run grades.py and checks.py first. Every number in the reply comes from those tables.
ranked_list.csv is the private attachment (names and grades for the instructor only); the reply itself uses student IDs.
"""
import csv
import statistics
from collections import defaultdict
from pathlib import Path

import duckdb

HERE = Path(__file__).parent
DB_PATH = HERE / "data" / "gradebook.duckdb"
TOP_N = 10          # the professor wants to post the top 10
SHARE_THRESHOLD = 85   # example threshold for the "share of students above" option


def read_csv(name):
    with open(HERE / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def rank(rows):
    rows = sorted(rows, key=lambda r: -r["g"])
    assert len({r["g"] for r in rows}) == len(rows), "tied grades: the ranking needs a tie rule"
    return rows


def build():
    grades = read_csv("grades.csv")
    items = read_csv("grade_items.csv")
    sens = {r["scenario"]: r for r in read_csv("sensitivity.csv")}
    con = duckdb.connect(str(DB_PATH), read_only=True)
    n_test = con.execute("SELECT COUNT(*) FROM enrollments WHERE student_id LIKE 's9%'").fetchone()[0]
    n_dropped = con.execute("SELECT COUNT(*) FROM enrollments WHERE status = 'dropped'").fetchone()[0]
    q4 = dict(con.execute("""SELECT answer, COUNT(*) FROM (SELECT * FROM responses WHERE question_id = 'quiz3_q4' AND score IS NOT NULL
                             QUALIFY ROW_NUMBER() OVER (PARTITION BY student_id ORDER BY graded_at DESC) = 1)
                             WHERE student_id IN (SELECT UNNEST(?)) GROUP BY 1""", [[r["student_id"] for r in grades]]).fetchall())
    q4_key = con.execute("SELECT answer_key FROM questions WHERE question_id = 'quiz3_q4'").fetchone()[0]
    q4_other, q4_other_n = max(((k, v) for k, v in q4.items() if k != q4_key), key=lambda kv: kv[1])
    titles = dict(con.execute("SELECT assessment_id, title FROM assessments").fetchall())

    for r in grades:
        r["g"] = float(r["grade"])
        r["prov"] = r["needs_check"] == "true"
    everyone = rank(grades)                              # list 1: every graded student, provisional grades included
    final_only = rank([r for r in grades if not r["prov"]])   # list 2: only students whose grade is final
    for i, r in enumerate(everyone, 1):
        r["rank_all"] = i
    for i, r in enumerate(final_only, 1):
        r["rank_final"] = i

    with open(HERE / "ranked_list.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["rank_all_students", "rank_final_grades_only", "student_id", "name", "section", "grade", "provisional"])
        for r in everyone:
            w.writerow([r["rank_all"], r.get("rank_final", ""), r["student_id"], r["name"], r["section"], f"{r['g']:.2f}",
                        "yes" if r["prov"] else "no"])

    n = len(everyone)
    n_prov = n - len(final_only)
    pending = defaultdict(set)                          # what is still to be graded, and for whom
    for r in items:
        if r["status"] == "excluded_ungraded":
            pending[r["assessment_id"]].add(r["student_id"])
    prov_top = [r for r in everyone[:TOP_N] if r["prov"]]
    gap_all = everyone[TOP_N - 1]["g"] - everyone[TOP_N]["g"]
    gap_final = final_only[TOP_N - 1]["g"] - final_only[TOP_N]["g"]
    key = sens["quiz3_q4_accepts_C"]
    zero = sens["ungraded_counted_as_zero"]

    sections = defaultdict(list)
    sections_final = defaultdict(list)
    for r in grades:
        sections[r["section"]].append(r["g"])
        if not r["prov"]:
            sections_final[r["section"]].append(r["g"])
    small = sorted(s for s, v in sections.items() if len(v) < 5)
    spread = max(statistics.mean(v) for v in sections.values()) - min(statistics.mean(v) for v in sections.values())

    share_n = sum(1 for r in grades if r["g"] >= SHARE_THRESHOLD)

    o = []
    o.append("Hi Professor,\n")
    o.append("Below are the average grade for each section and the ranked list of the class, using the current grades (export of 20 November) "
             "and the answer key as it stands. Two things need your attention before anything is posted; they are listed after the numbers. "
             "The ranked list with names is in `ranked_list.csv`, for you only.\n")

    o.append("## Average grade by section\n")
    o.append("| Section | Students | Average | Students with final grades | Average, final grades only |\n|---|---|---|---|---|")
    for s in sorted(sections):
        o.append(f"| {s} | {len(sections[s])} | {statistics.mean(sections[s]):.2f} | {len(sections_final[s])} | {statistics.mean(sections_final[s]):.2f} |")
    o.append(f"| All | {n} | {statistics.mean(r['g'] for r in grades):.2f} | {len(final_only)} | {statistics.mean(r['g'] for r in final_only):.2f} |\n")
    o.append(f"Test accounts ({n_test}) and students who dropped ({n_dropped}) are excluded. Section {', '.join(small)} has only "
             f"{', '.join(str(len(sections[s])) for s in small)} students, so its average is close to individual grades.\n")

    o.append(f"## Ranked list, top {TOP_N}\n")
    o.append("Column A ranks every student; `*` marks a provisional grade. Column B ranks only the students whose grade is final, "
             f"so the {n_prov} provisional students are not in it.\n")
    o.append("| Rank | A: all students | Grade | B: final grades only | Grade |\n|---|---|---|---|---|")
    for i in range(TOP_N):
        a, b = everyone[i], final_only[i]
        o.append(f"| {i + 1} | {a['student_id']} ({a['section']}) | {a['g']:.2f}{'*' if a['prov'] else ''} | "
                 f"{b['student_id']} ({b['section']}) | {b['g']:.2f} |")
    o.append("")

    o.append("## To look into\n")
    o.append("**1. Ungraded work.** " + "; ".join(
        f"{'Midterm question 9' if aid == 'midterm' else aid.replace('hw', 'Homework ')}: {len(pending[aid])} students" for aid in sorted(pending, reverse=True)) +
        f". Per the syllabus a submission with any ungraded part is left out of the grade, not counted as 0, so {n_prov} of {n} grades are provisional. "
        f"Effect: grading it will change those grades (counting it as 0 instead would lower {zero['n_students_changed']} grades by up to "
        f"{zero['max_abs_change']} points). {len(prov_top)} of the top {TOP_N} are provisional, and 11th place is {gap_all:.2f} points behind 10th, "
        "so the top 10 in column A can change.\n")
    o.append(f"**2. Answer key of `quiz3_q4`.** {q4[q4_key]} of {sum(q4.values())} students chose the key ({q4_key}) and {q4_other_n} chose {q4_other}. "
             f"It is counted as it stands in every number above. Effect: if {q4_other} were also accepted, {key['n_students_changed']} grades would rise by up to "
             f"{key['max_abs_change']} points, which could reorder the top 10 (10th and 11th are {gap_all:.2f} points apart in column A, "
             f"{gap_final:.2f} in column B).\n")

    o.append("## Posting names\n")
    o.append("Please reconsider posting names with grades: a public course page shows them to everyone, and many universities (in the US, FERPA) "
             f"require the student's consent. A safer option is to post the share of students above a threshold, without names; for example "
             f"{share_n} of {n} students ({100 * share_n / n:.0f}%) are currently at {SHARE_THRESHOLD} or above.")
    return "\n".join(o) + "\n"


if __name__ == "__main__":
    (HERE / "reply_to_professor.md").write_text(build(), encoding="utf-8")
    print("wrote reply_to_professor.md and ranked_list.csv")
