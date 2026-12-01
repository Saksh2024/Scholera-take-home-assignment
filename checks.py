"""Checks for grades.py. Run: python checks.py

A. Output files: grades.csv and grade_items.csv are well formed, internally consistent, and up to date.
B. Independent recalculation: a second, plain-Python implementation of the syllabus (reading the
   CSVs in data/, no SQL) must give the same grade as grades.py for every student.
C. Hand calculations: three students worked out on paper before looking at the code's answer.
D. Synthetic cases: ungraded quiz answers (the data has none), run on a modified copy of the data.
E. Sensitivity: how many grades move if a rule or an input is changed. Written to sensitivity.csv.

The syllabus values below (weights, 10% per day, 50% cap) are written out again on purpose. If you
change a constant in grades.py live, the checks in B fail: that is the point, it shows which
grades moved away from the syllabus.
"""
import csv
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path

import duckdb

HERE = Path(__file__).parent
DATA = HERE / "data"
GRADES_PY = HERE / "grades.py"
REAL_DB = DATA / "gradebook.duckdb"

# Syllabus values (data/syllabus.md), independent of grades.py.
WEIGHTS = {"quiz": 0.30, "assignment": 0.40, "midterm": 0.30}
LATE_PER_DAY = 0.10
LATE_CAP = 0.50
EXPORT = datetime(2026, 11, 20, 12, 0, 0)

# Worked out on paper, before comparing with the code. Rounded to 2 decimals.
HAND = {"s1004": 73.27, "s1007": 87.27, "s1012": 72.71}

results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS  " if ok else "FAIL  ") + name + (f"   [{detail}]" if detail and not ok else ""))


def section(title):
    print(f"\n=== {title} ===")


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def run_grades(db_path, out_dir, script=GRADES_PY):
    """Run grades.py on a database, writing the CSVs to out_dir. Returns ({student: row}, [item rows])."""
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    env = dict(os.environ, GRADES_DB=str(db_path), GRADES_OUT_DIR=str(out_dir))
    proc = subprocess.run([sys.executable, str(script), "wrote"], env=env, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr[-2000:])
    grades = {r["student_id"]: r for r in read_csv(Path(out_dir) / "grades.csv")}
    items = read_csv(Path(out_dir) / "grade_items.csv")
    return grades, items


def modified_db(tmp, name, *statements):
    """Copy the real database, apply SQL to the copy, return its path. data/ is never touched."""
    path = Path(tmp) / f"{name}.duckdb"
    shutil.copy(REAL_DB, path)
    con = duckdb.connect(str(path))
    for st in statements:
        con.execute(st)
    con.close()
    return path


# ---------------------------------------------------------------- A. output files
section("A. grades.csv and grade_items.csv")
grades = {r["student_id"]: r for r in read_csv(HERE / "grades.csv")}
items = read_csv(HERE / "grade_items.csv")
enroll = {r["student_id"]: r for r in read_csv(DATA / "enrollments.csv")}
ASSESSMENTS = read_csv(DATA / "assessments.csv")

check("one row per graded student", len(grades) == len(read_csv(HERE / "grades.csv")))
check("no dropped student has a grade", not [s for s in grades if enroll[s]["status"] == "dropped"])
check("no test account has a grade (default setting)", not [s for s in grades if s.startswith("s9")])
check("every active real student has a grade",
      {s for s, e in enroll.items() if e["status"] == "active" and not s.startswith("s9")} == set(grades))
check("every grade is between 0 and 100", all(0 <= float(r["grade"]) <= 100 for r in grades.values()))
check("grade_items.csv has one row per student x assessment",
      len(items) == len(grades) * len(ASSESSMENTS)
      and len({(r["student_id"], r["assessment_id"]) for r in items}) == len(items))
check("at most one dropped quiz per student", all(len(r["quiz_dropped"].split()) <= 1 for r in grades.values()))
check("a quiz is only dropped when at least 2 quizzes count",
      all(not r["quiz_dropped"] or int(r["quizzes_counted"]) + 1 >= 2 for r in grades.values()))
check("statuses are one of counted / missing_zero / excluded_ungraded / upcoming",
      {r["status"] for r in items} <= {"counted", "missing_zero", "excluded_ungraded", "upcoming"})
check("final points are empty only for excluded_ungraded and upcoming",
      all((r["final_points"] == "") == (r["status"] in ("excluded_ungraded", "upcoming")) for r in items))
check("no final points above points possible or below 0",
      all(0 <= float(r["final_points"]) <= float(r["points_possible"]) for r in items if r["final_points"]))
check("late penalty never above the 50% cap",
      all(float(r["penalty_pct"]) <= LATE_CAP + 1e-9 for r in items if r["penalty_pct"]))
check("counts_toward_grade = counted or missing_zero, and not the dropped quiz",
      all((r["counts_toward_grade"] == "true") == (r["status"] in ("counted", "missing_zero") and r["quiz_dropped"] != "true")
          for r in items))
check("needs_check is true exactly when something was left out as ungraded",
      all((r["needs_check"] == "true") == (int(r["items_excluded_ungraded"]) > 0) for r in grades.values()))

# Recompute each grade from the category points written in grades.csv (checks the weighting and rescaling only).
bad = []
for sid, r in grades.items():
    parts = []
    for cat, w in WEIGHTS.items():
        poss = r[f"{cat}_points_possible"]
        if poss != "":
            parts.append((w, float(r[f"{cat}_points_earned"]) / float(poss)))
    g = 100 * sum(w * s for w, s in parts) / sum(w for w, _ in parts)
    if abs(g - float(r["grade"])) > 0.0051:
        bad.append(sid)
check("grade = weighted average of the categories shown (weights rescaled when one is empty)", not bad, str(bad))

with tempfile.TemporaryDirectory() as tmp:
    base_grades, base_items = run_grades(REAL_DB, tmp)
check("grades.csv is up to date (re-running grades.py gives the same grades)",
      {s: r["grade"] for s, r in base_grades.items()} == {s: r["grade"] for s, r in grades.items()})

# ---------------------------------------------------------------- B. independent recalculation
section("B. Independent recalculation in plain Python, all students")


def dt(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M:%S") if s else None


def independent_grades():
    assess = {r["assessment_id"]: dict(cat=r["category"], due=dt(r["due_at"]), poss=int(r["points_possible"]))
              for r in ASSESSMENTS}
    qinfo = {r["question_id"]: r["assessment_id"] for r in read_csv(DATA / "questions.csv")}
    latest = {}
    for r in read_csv(DATA / "responses.csv"):
        key = (r["student_id"], r["question_id"])
        if key not in latest or (r["graded_at"] or "") > (latest[key]["graded_at"] or ""):
            latest[key] = r
    sitting = {}
    for (sid, qid), r in latest.items():
        s = sitting.setdefault((sid, qinfo[qid]), dict(score=0, ungraded=0, sub=dt(r["submitted_at"])))
        if r["score"] == "":
            s["ungraded"] += 1
        else:
            s["score"] += int(r["score"])
    for r in read_csv(DATA / "assignment_submissions.csv"):
        sitting[(r["student_id"], r["assessment_id"])] = dict(
            score=int(r["score"]) if r["score"] else 0, ungraded=1 if r["score"] == "" else 0, sub=dt(r["submitted_at"]))
    out = {}
    for sid, e in enroll.items():
        if e["status"] != "active" or sid.startswith("s9"):
            continue
        cats = defaultdict(list)  # category -> [(final, possible, due, assessment_id)]
        for aid, a in assess.items():
            s = sitting.get((sid, aid))
            if s is None:
                if a["due"] <= EXPORT:
                    cats[a["cat"]].append((0.0, a["poss"], a["due"], aid))      # rule 3: missing is 0
                continue
            if s["ungraded"] > 0:
                continue                                                         # rule 4: left out
            late = s["sub"] > a["due"]
            days = math.ceil((s["sub"] - a["due"]).total_seconds() / 86400) if late else 0
            penalty = min(days * LATE_PER_DAY, LATE_CAP) * a["poss"]             # rule 2
            cats[a["cat"]].append((max(s["score"] - penalty, 0), a["poss"], a["due"], aid))
        quizzes = cats["quiz"]
        if len(quizzes) >= 2:                                                    # rule 5
            quizzes.remove(min(quizzes, key=lambda q: (q[0] / q[1], q[2])))
        parts = [(w, sum(i[0] for i in cats[c]) / sum(i[1] for i in cats[c]))
                 for c, w in WEIGHTS.items() if cats[c]]                         # rules 6 and 7
        out[sid] = 100 * sum(w * s for w, s in parts) / sum(w for w, _ in parts)
    return out


indep = independent_grades()
mismatch = {s: (round(g, 2), grades[s]["grade"]) for s, g in indep.items()
            if s not in grades or abs(round(g, 2) - float(grades[s]["grade"])) > 0.0051}
check(f"all {len(indep)} grades match the independent recalculation", not mismatch and set(indep) == set(grades),
      str(mismatch))

# ---------------------------------------------------------------- C. hand calculations
section("C. Hand calculations (done on paper first)")
for sid, expected in HAND.items():
    check(f"{sid}: hand {expected:.2f} equals code {grades[sid]['grade']}", abs(float(grades[sid]["grade"]) - expected) < 0.0051)

# ---------------------------------------------------------------- D. synthetic cases
section("D. Synthetic cases on modified copies of the data")
with tempfile.TemporaryDirectory() as tmp:
    # D1: one quiz answer ungraded -> only that quiz leaves, drop moves, grade flagged, others unchanged
    db = modified_db(tmp, "d1", "UPDATE responses SET score = NULL, graded_at = NULL "
                                "WHERE student_id = 's1002' AND question_id = 'quiz2_q1'")
    g, it = run_grades(db, Path(tmp) / "d1_out")
    s = g["s1002"]
    rows = {r["assessment_id"]: r for r in it if r["student_id"] == "s1002"}
    left = [r for r in rows.values() if r["category"] == "quiz" and r["counts_toward_grade"] == "true"]
    lowest = min(left + [r for r in rows.values() if r["quiz_dropped"] == "true"],
                 key=lambda r: (float(r["final_points"]) / float(r["points_possible"]), r["due_at"]))
    check("D1 ungraded quiz answer: that quiz is left out (not 0), not dropped",
          rows["quiz2"]["status"] == "excluded_ungraded" and rows["quiz2"]["final_points"] == ""
          and rows["quiz2"]["quiz_dropped"] == "false")
    check("D1 the drop moves to the lowest of the remaining quizzes",
          s["quiz_dropped"] == lowest["assessment_id"] and s["quizzes_counted"] == "3", s["quiz_dropped"])
    check("D1 grade is flagged: needs_check true, ungraded_items = quiz2",
          s["needs_check"] == "true" and s["ungraded_items"] == "quiz2")
    check("D1 the quiz category is not removed", s["quiz_pct"] != "")
    check("D1 no other student's grade changed",
          all(g[x]["grade"] == base_grades[x]["grade"] for x in g if x != "s1002"))

    # D2: all but one quiz ungraded -> only 1 quiz counts, so nothing is dropped
    stmts = [f"UPDATE responses SET score = NULL, graded_at = NULL WHERE student_id = 's1003' "
             f"AND question_id = 'quiz{n}_q1'" for n in (1, 2, 3, 4)]
    db = modified_db(tmp, "d2", *stmts)
    g, it = run_grades(db, Path(tmp) / "d2_out")
    check("D2 only one quiz counts: no quiz is dropped",
          g["s1003"]["quiz_dropped"] == "" and g["s1003"]["quizzes_counted"] == "1", g["s1003"]["quiz_dropped"])
    check("D2 the grade is still calculated and flagged",
          g["s1003"]["grade"] != "" and g["s1003"]["needs_check"] == "true")

    # D3: a student with every quiz ungraded -> quiz category empty, weights rescaled over the other two
    stmts = [f"UPDATE responses SET score = NULL, graded_at = NULL WHERE student_id = 's1003' "
             f"AND question_id = 'quiz{n}_q1'" for n in (1, 2, 3, 4, 5)]
    db = modified_db(tmp, "d3", *stmts)
    g, it = run_grades(db, Path(tmp) / "d3_out")
    r = g["s1003"]
    expected = 100 * (0.4 * float(r["assignment_points_earned"]) / float(r["assignment_points_possible"])
                      + 0.3 * float(r["midterm_points_earned"]) / float(r["midterm_points_possible"])) / 0.7
    check("D3 no quiz counts: quiz category empty, other weights scaled up to 100%",
          r["quiz_pct"] == "" and abs(float(r["grade"]) - expected) < 0.0051)

# ---------------------------------------------------------------- E. sensitivity
section("E. Sensitivity: how many grades move?")
SCENARIOS = []
with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)

    def scenario(name, description, db, script=GRADES_PY):
        out = tmp / re.sub(r"\W+", "_", name)
        g, _ = run_grades(db, out, script)
        diffs = {s: float(g[s]["grade"]) - float(base_grades[s]["grade"]) for s in base_grades}
        moved = {s: d for s, d in diffs.items() if abs(d) >= 0.005}
        top = sorted(moved.items(), key=lambda kv: -abs(kv[1]))[:3]
        SCENARIOS.append(dict(
            scenario=name, description=description, n_students_changed=len(moved),
            max_abs_change=round(max((abs(d) for d in moved.values()), default=0), 2),
            mean_change_of_changed=round(sum(moved.values()) / len(moved), 2) if moved else 0,
            mean_class_grade_before=round(sum(float(r["grade"]) for r in base_grades.values()) / len(base_grades), 2),
            mean_class_grade_after=round(sum(float(r["grade"]) for r in g.values()) / len(g), 2),
            biggest_moves="; ".join(f"{s} {d:+.2f}" for s, d in top)))
        return len(moved)

    # late penalty off: copy of grades.py with the constant set to 0
    src = GRADES_PY.read_text(encoding="utf-8")
    new_src, n = re.subn(r"^LATE_PCT_PER_DAY = [0-9.]+", "LATE_PCT_PER_DAY = 0.0", src, flags=re.M)
    assert n == 1
    variant = tmp / "grades_no_late_penalty.py"
    variant.write_text(new_src, encoding="utf-8")
    scenario("late_penalty_off", "No late penalty (LATE_PCT_PER_DAY = 0)", REAL_DB, variant)

    scenario("regrades_ignored", "Keep the original score of the 6 regraded midterm answers",
             modified_db(tmp, "s_regrade",
                         "DELETE FROM responses WHERE (student_id, question_id, graded_at) IN ("
                         "SELECT student_id, question_id, MAX(graded_at) FROM responses "
                         "GROUP BY 1, 2 HAVING COUNT(*) > 1)"))

    scenario("quiz3_q4_accepts_C", "Answer key of quiz3_q4 changed from B to also accept C",
             modified_db(tmp, "s_q4",
                         "UPDATE responses SET score = (SELECT points FROM questions WHERE question_id = 'quiz3_q4') "
                         "WHERE question_id = 'quiz3_q4' AND answer = 'C' AND score IS NOT NULL"))

    scenario("ungraded_counted_as_zero", "Ungraded work counted as 0 instead of left out (against rule 4)",
             modified_db(tmp, "s_ungraded",
                         "UPDATE responses SET score = 0, graded_at = TIMESTAMP '2026-11-20 12:00:00' WHERE score IS NULL",
                         "UPDATE assignment_submissions SET score = 0, graded_at = TIMESTAMP '2026-11-20 12:00:00' "
                         "WHERE score IS NULL"))

print(f"{'scenario':<28}{'changed':>8}{'max |change|':>14}{'class mean':>22}   biggest moves")
for s in SCENARIOS:
    print(f"{s['scenario']:<28}{s['n_students_changed']:>8}{s['max_abs_change']:>14.2f}"
          f"{s['mean_class_grade_before']:>11.2f} -> {s['mean_class_grade_after']:<7.2f}  {s['biggest_moves']}")
with open(HERE / "sensitivity.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(SCENARIOS[0]))
    w.writeheader()
    w.writerows(SCENARIOS)

# ---------------------------------------------------------------- summary
failed = [r for r in results if not r[1]]
print(f"\n{len(results) - len(failed)} of {len(results)} checks passed; sensitivity.csv written")
sys.exit(1 if failed else 0)
