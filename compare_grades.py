"""Show which grades moved between the real grades.csv and a changed run.

    $env:GRADES_OUT_DIR = "D:\\Scholera\\demo_out"     # where the changed run writes its files
    python grades.py "grades, count"                   # after editing a rule at the top of grades.py
    python compare_grades.py D:\\Scholera\\demo_out     # who moved, by how much

Reads grades.csv in this folder (the committed grades) and grades.csv in the folder you give. Changes nothing.
"""
import csv
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).parent


def read(path):
    with open(path, newline="", encoding="utf-8") as f:
        return {r["student_id"]: r for r in csv.DictReader(f)}


def main():
    if len(sys.argv) != 2:
        sys.exit("usage: python compare_grades.py <folder with the changed grades.csv>")
    old = read(HERE / "grades.csv")
    new = read(Path(sys.argv[1]) / "grades.csv")
    moved = []
    for sid in sorted(set(old) | set(new)):
        a = float(old[sid]["grade"]) if sid in old else None
        b = float(new[sid]["grade"]) if sid in new else None
        if a is None or b is None:
            moved.append((sid, a, b, None))
        elif round(b - a, 2) != 0:
            moved.append((sid, a, b, b - a))
    print(f"students graded: {len(old)} before, {len(new)} after")
    print(f"class mean: {statistics.mean(float(r['grade']) for r in old.values()):.2f} before, "
          f"{statistics.mean(float(r['grade']) for r in new.values()):.2f} after")
    print(f"grades that moved: {len(moved)}\n")
    if moved:
        print(f"{'student':8} {'before':>7} {'after':>7} {'change':>7}")
        for sid, a, b, d in sorted(moved, key=lambda m: -abs(m[3] or 0)):
            print(f"{sid:8} {a if a is not None else '-':>7} {b if b is not None else '-':>7} {f'{d:+.2f}' if d is not None else 'new/gone':>7}")


if __name__ == "__main__":
    main()
