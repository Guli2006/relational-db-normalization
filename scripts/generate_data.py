"""Generate a synthetic, deliberately MESSY, unnormalised registration export.

It imitates a flat spreadsheet export from a student-information system: one
row per (student, course, semester), with every student, course, department
and instructor detail repeated on every row. All people are fictional.

Injected data-quality problems (handled by scripts/preprocess.py):
  * inconsistent whitespace / letter case in names, e-mails and course codes
  * exact duplicate rows
  * a few rows contradicting a functional dependency (typo in an e-mail,
    stale course title) - detected and repaired by majority vote
  * missing grades for the semester that is still in progress
"""
from __future__ import annotations

import csv
import random
import unicodedata
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "data" / "raw" / "registrations_export.csv"
PREREQ_OUT = OUT.with_name("course_prerequisites.csv")
rng = random.Random(2025)

DEPARTMENTS = {
    "CENG": ("Computer Engineering", "Faculty of Engineering"),
    "CS": ("Computer Science", "Faculty of Science"),
    "MATH": ("Mathematics", "Faculty of Science"),
    "STAT": ("Statistics", "Faculty of Science"),
    "EEE": ("Electrical and Electronics Engineering", "Faculty of Engineering"),
}

# code: (title, credits, prerequisites)
COURSES = {
    "CS1101": ("Introduction to Programming", 6, []),
    "CS1102": ("Object-Oriented Programming", 6, ["CS1101"]),
    "CS2101": ("Data Structures", 6, ["CS1102"]),
    "CS2102": ("Discrete Mathematics", 5, []),
    "CS2201": ("Database Management Systems", 6, ["CS2101"]),
    "CS3101": ("Algorithm Design and Analysis", 6, ["CS2101", "CS2102"]),
    "CS3102": ("Operating Systems", 6, ["CS2101"]),
    "CS3201": ("Computer Networks", 5, ["CS3102"]),
    "CS4101": ("Combinatorial Optimization", 5, ["CS3101", "MATH2201"]),
    "CS4102": ("Graph Theory and Algorithms", 5, ["CS3101"]),
    "CENG2001": ("Digital Logic Design", 6, []),
    "CENG3001": ("Computer Architecture", 6, ["CENG2001"]),
    "CENG3502": ("Software Engineering", 5, ["CS1102"]),
    "MATH1101": ("Calculus I", 7, []),
    "MATH1102": ("Calculus II", 7, ["MATH1101"]),
    "MATH2201": ("Linear Algebra", 6, []),
    "MATH3101": ("Numerical Analysis", 6, ["MATH1102", "MATH2201"]),
    "MATH3301": ("Mathematical Programming", 6, ["MATH2201"]),
    "STAT2001": ("Probability", 6, ["MATH1101"]),
    "STAT2002": ("Statistical Inference", 6, ["STAT2001"]),
    "EEE2101": ("Circuit Analysis", 6, ["MATH1101"]),
    "EEE3201": ("Signals and Systems", 6, ["EEE2101", "MATH1102"]),
}

FIRST = ["Ayşe", "Mehmet", "Elif", "Can", "Zeynep", "Emre", "Selin", "Burak", "Deniz", "Merve",
         "Aziz", "Maral", "Leyla", "Nursultan", "Aigerim", "Timur", "Dilnoza", "Rustam", "Ali", "Fatma",
         "Anna", "Lukas", "Sofia", "Mateo", "Ines", "Jonas", "Yusuf", "Ece", "Kerem", "Gülnar"]
LAST = ["Yılmaz", "Kaya", "Demir", "Şahin", "Çelik", "Arslan", "Doğan", "Kılıç", "Aydın", "Öztürk",
        "Karimov", "Nazarova", "Annayev", "Berdiyeva", "Ismoilov", "Müller", "Rossi", "García",
        "Novak", "Kowalski", "Polat", "Erdem", "Koç", "Aslan", "Tekin"]
ROOMS = ["B101", "B102", "B205", "C301", "C302", "A-Amfi", "Lab-1", "Lab-2"]
SEMESTERS = ["2023-Fall", "2024-Spring", "2024-Fall", "2025-Spring", "2025-Fall"]
CURRENT = "2025-Fall"
GRADES = ["AA", "BA", "BB", "CB", "CC", "DC", "DD", "FD", "FF"]
GRADE_WEIGHTS = [12, 14, 18, 16, 14, 9, 7, 4, 6]

TR = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")


def email(first: str, last: str, n: int) -> str:
    local = f"{first}.{last}{n}".translate(TR)
    local = unicodedata.normalize("NFKD", local).encode("ascii", "ignore").decode().lower()
    return local + "@ogr.example.edu.tr"


def messy(s: str) -> str:
    r = rng.random()
    if r < 0.04:
        return "  " + s + " "
    if r < 0.07:
        return s.upper()
    return s


def messy_code(code: str) -> str:
    r = rng.random()
    if r < 0.05:
        return code.lower()
    if r < 0.08:
        i = next(k for k, ch in enumerate(code) if ch.isdigit())
        return code[:i] + " " + code[i:]
    return code


def main() -> None:
    # Instructors (also act as advisors)
    instructors = {}
    for i in range(1, 19):
        name = f"Dr. {rng.choice(FIRST)} {rng.choice(LAST)}"
        instructors[f"I{i:03d}"] = name

    # Students
    students = {}
    for i in range(1, 401):
        first, last = rng.choice(FIRST), rng.choice(LAST)
        dept = rng.choices(list(DEPARTMENTS), weights=[30, 30, 15, 10, 15])[0]
        sid = f"20{rng.choice([21, 22, 23])}{i:04d}"
        students[sid] = {
            "name": f"{first} {last}", "email": email(first, last, i), "dept": dept,
            "advisor": rng.choice(list(instructors)),
        }

    # Sections offered each semester
    sections = {}
    for sem in SEMESTERS:
        for code in COURSES:
            for sec in range(1, rng.choice([2, 2, 3]) if code.endswith("101") else 2):
                sections[(code, sem, sec)] = (rng.choice(list(instructors)), rng.choice(ROOMS))

    rows = []
    for sid, st in students.items():
        start = rng.randrange(0, 3)
        taken = set()
        for sem in SEMESTERS[start:]:
            options = [c for c in COURSES if c not in taken and all(p in taken for p in COURSES[c][2])]
            rng.shuffle(options)
            for code in options[: rng.randint(3, 5)]:
                secs = [k for k in sections if k[0] == code and k[1] == sem]
                c, s, sec = rng.choice(secs)
                inst, room = sections[(c, s, sec)]
                grade = "" if sem == CURRENT else rng.choices(GRADES, GRADE_WEIGHTS)[0]
                if grade not in ("FF", "FD"):
                    taken.add(code)
                title, credits, _ = COURSES[code]
                course_dept = "MATH" if code.startswith("MATH") else "STAT" if code.startswith("STAT") \
                    else "EEE" if code.startswith("EEE") else "CENG" if code.startswith("CENG") else "CS"
                rows.append({
                    "student_id": sid,
                    "student_name": messy(st["name"]),
                    "student_email": messy(st["email"]),
                    "dept_code": st["dept"],
                    "dept_name": DEPARTMENTS[st["dept"]][0],
                    "faculty": DEPARTMENTS[st["dept"]][1],
                    "advisor_id": st["advisor"],
                    "advisor_name": instructors[st["advisor"]],
                    "course_code": messy_code(code),
                    "course_title": title,
                    "credits": credits,
                    "course_dept": course_dept,
                    "semester": sem,
                    "section": sec,
                    "instructor_id": inst,
                    "instructor_name": instructors[inst],
                    "room": room,
                    "grade": grade,
                })

    # FD-violating noise: e-mail typos and a stale course title.
    for r in rng.sample(rows, 6):
        r["student_email"] = r["student_email"].replace("@", "@@")
    for r in rng.sample([r for r in rows if r["course_code"].upper().replace(" ", "") == "CS2201"], 4):
        r["course_title"] = "Database Systems"  # old catalogue name

    # Exact duplicates (e.g. the export was concatenated twice in places).
    rows += [dict(r) for r in rng.sample(rows, 40)]
    rng.shuffle(rows)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} rows x {len(rows[0])} columns to {OUT}")

    # The course catalogue's prerequisite list is a separate (clean) source.
    with PREREQ_OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["course_code", "prereq_code"])
        for code, (_, _, pre) in COURSES.items():
            for p in pre:
                w.writerow([code, p])
    print(f"wrote prerequisites to {PREREQ_OUT}")


if __name__ == "__main__":
    main()
