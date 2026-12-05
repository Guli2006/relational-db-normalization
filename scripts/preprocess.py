"""Clean the raw export, check it against the functional dependencies,
repair violations, and load it into the normalised SQLite database.

    python scripts/preprocess.py            # -> data/university.db + docs/data_quality_report.md

Pipeline
  1. standardise text   (trim whitespace, normalise case, canonical course codes)
  2. remove exact duplicate rows
  3. for every FD  X -> Y, find X-values with more than one Y-value in the
     data; repair them by majority vote and log every change
  4. split the flat table into the BCNF relations and bulk-insert them
  5. verify: the join view reproduces the cleaned data exactly (lossless)
"""
from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from normalization.analyze_university import RULES  # noqa: E402

RAW = ROOT / "data" / "raw" / "registrations_export.csv"
PREREQ = ROOT / "data" / "raw" / "course_prerequisites.csv"
DB = ROOT / "data" / "university.db"
SCHEMA = ROOT / "sql" / "schema.sql"
REPORT = ROOT / "docs" / "data_quality_report.md"


# ----------------------------------------------------------------- step 1
def standardise(df: pd.DataFrame) -> pd.DataFrame:
    """Purely syntactic fixes. Note: ALL-CAPS names are NOT lower-cased here.
    Turkish dotted/dotless i makes that ambiguous ("YILMAZ" -> "Yılmaz" but
    "ISMOILOV" -> "Ismoilov"). They are fixed in step 3 instead, because
    student_id -> student_name lets us take the spelling used in the majority
    of that student's rows."""
    df = df.copy()
    for col in df.columns:
        df[col] = df[col].fillna("").astype(str).str.strip().str.replace(r"\s+", " ", regex=True)
    df["student_email"] = df["student_email"].str.lower()
    df["course_code"] = df["course_code"].str.upper().str.replace(" ", "", regex=False)
    df["grade"] = df["grade"].str.upper().replace("", pd.NA)
    return df


# ----------------------------------------------------------------- step 3
def fd_violations(df: pd.DataFrame, lhs: list[str], rhs: list[str]) -> pd.DataFrame:
    """Rows of LHS values that map to more than one RHS combination."""
    g = df.groupby(lhs, dropna=False)[rhs].nunique(dropna=False)
    bad = g[(g > 1).any(axis=1)]
    return bad.reset_index()


def repair_by_majority(df: pd.DataFrame, lhs: list[str], rhs: list[str], log: list[dict]) -> pd.DataFrame:
    for col in rhs:
        counts = df.groupby(lhs + [col], dropna=False).size().rename("n").reset_index()
        # Most frequent value per LHS (ties -> lexicographically smallest, deterministic).
        counts = counts.sort_values(lhs + ["n", col], ascending=[True] * len(lhs) + [False, True])
        winner = counts.drop_duplicates(lhs).set_index(lhs)[col]
        fixed = df.join(winner.rename("_fix"), on=lhs)
        changed = fixed[col].ne(fixed["_fix"]) & fixed["_fix"].notna()
        for _, r in fixed[changed].iterrows():
            log.append({"rule": " ".join(lhs), "column": col,
                        "key": ", ".join(f"{k}={r[k]}" for k in lhs),
                        "old": r[col], "new": r["_fix"]})
        df[col] = fixed["_fix"].where(fixed["_fix"].notna(), df[col])
    return df


def check_and_repair(df: pd.DataFrame, log: list[dict]) -> tuple[pd.DataFrame, list[tuple[str, int]]]:
    summary = []
    for fd in RULES:
        lhs, rhs = sorted(fd.lhs), sorted(fd.rhs)
        bad = fd_violations(df, lhs, rhs)
        summary.append((str(fd), len(bad)))
        if len(bad):
            df = repair_by_majority(df, lhs, rhs, log)
            assert fd_violations(df, lhs, rhs).empty, f"repair failed for {fd}"
    return df, summary


# ----------------------------------------------------------------- step 4
def split(df: pd.DataFrame) -> dict[str, pd.DataFrame]:
    depts = df[["dept_code", "dept_name", "faculty"]].drop_duplicates()
    # Departments that only appear as a course's department.
    course_depts = df[["course_dept"]].drop_duplicates().rename(columns={"course_dept": "dept_code"})
    missing = course_depts[~course_depts.dept_code.isin(depts.dept_code)]
    if len(missing):
        raise ValueError(f"courses refer to unknown departments: {missing.dept_code.tolist()}")

    instructors = pd.concat([
        df[["instructor_id", "instructor_name"]].rename(columns={"instructor_name": "full_name"}),
        df[["advisor_id", "advisor_name"]].rename(columns={"advisor_id": "instructor_id",
                                                           "advisor_name": "full_name"}),
    ]).drop_duplicates()
    if instructors.instructor_id.duplicated().any():
        raise ValueError("same instructor id used with different names for teaching and advising")

    return {
        "department": depts,
        "instructor": instructors,
        "student": df[["student_id", "student_name", "student_email", "dept_code", "advisor_id"]]
        .drop_duplicates().rename(columns={"student_name": "full_name", "student_email": "email"}),
        "course": df[["course_code", "course_title", "credits", "course_dept"]].drop_duplicates()
        .rename(columns={"course_title": "title", "course_dept": "dept_code"}),
        "section": df[["course_code", "semester", "section", "instructor_id", "room"]].drop_duplicates()
        .rename(columns={"section": "section_no"}),
        "enrollment": df[["student_id", "course_code", "semester", "section", "grade"]]
        .rename(columns={"section": "section_no"}),
    }


def load(tables: dict[str, pd.DataFrame], db_path: Path) -> sqlite3.Connection:
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(db_path)
    con.executescript(SCHEMA.read_text())
    order = ["department", "instructor", "student", "course", "section", "enrollment"]
    for name in order:
        t = tables[name].astype(object).where(tables[name].notna(), None)
        cols = ", ".join(t.columns)
        marks = ", ".join("?" * len(t.columns))
        con.executemany(f"INSERT INTO {name} ({cols}) VALUES ({marks})", t.itertuples(index=False, name=None))
    pre = pd.read_csv(PREREQ)
    con.executemany("INSERT INTO prerequisite VALUES (?, ?)", pre.itertuples(index=False, name=None))
    con.commit()
    bad_fk = con.execute("PRAGMA foreign_key_check").fetchall()
    if bad_fk:
        raise RuntimeError(f"foreign key violations: {bad_fk[:5]}")
    return con


# ----------------------------------------------------------------- step 5
def verify_lossless(con: sqlite3.Connection, clean: pd.DataFrame) -> bool:
    flat = pd.read_sql("SELECT * FROM registration_flat", con)
    cols = list(clean.columns)
    a = clean[cols].astype(str).sort_values(cols).reset_index(drop=True)
    b = flat[cols].astype(str).replace({"None": "<NA>"}).sort_values(cols).reset_index(drop=True)
    return a.equals(b)


def cells(df: pd.DataFrame) -> int:
    return df.shape[0] * df.shape[1]


def run(raw_path: Path = RAW, db_path: Path = DB, report_path: Path | None = REPORT) -> dict:
    raw = pd.read_csv(raw_path, dtype=str, keep_default_na=False)
    log: list[dict] = []

    df = standardise(raw)
    n_before = len(df)
    df = df.drop_duplicates().reset_index(drop=True)
    n_dupes = n_before - len(df)

    df, fd_summary = check_and_repair(df, log)
    df = df.drop_duplicates().reset_index(drop=True)  # repairs can create new duplicates
    df["credits"] = df["credits"].astype(int)
    df["section"] = df["section"].astype(int)

    tables = split(df)
    con = load(tables, db_path)
    lossless = verify_lossless(con, df)

    stats = {
        "raw_rows": len(raw), "duplicates_removed": n_dupes, "clean_rows": len(df),
        "repairs": len(log), "lossless": lossless,
        "cells_flat": cells(df), "cells_normalised": sum(cells(t) for t in tables.values()),
        "rows_per_table": {k: len(v) for k, v in tables.items()},
    }
    con.close()
    if report_path:
        write_report(report_path, raw, df, stats, fd_summary, log)
    return stats


def fold(x) -> str:
    """Case-insensitive comparison that also treats Turkish I/ı/İ/i as equal."""
    return str(x).replace("ı", "i").replace("İ", "i").replace("I", "i").lower()


def write_report(path, raw, df, stats, fd_summary, log) -> None:
    whitespace = int(raw.apply(lambda c: c.str.len().ne(c.str.strip().str.len())).sum().sum())
    bad_codes = int((~raw.course_code.str.fullmatch(r"[A-Z]+\d{4}")).sum())
    caps = int((raw.student_name.str.strip() == raw.student_name.str.strip().str.upper()).sum())
    bad_mail = int(raw.student_email.str.count("@").ne(1).sum())
    saved = 1 - stats["cells_normalised"] / stats["cells_flat"]
    lines = [
        "# Data quality report (generated)", "",
        "_Generated by `python scripts/preprocess.py`._", "",
        "## Cleaning", "",
        "| issue | rows / cells |", "|---|---|",
        f"| raw rows | {stats['raw_rows']:,} |",
        f"| cells with leading/trailing whitespace | {whitespace} |",
        f"| non-canonical course codes (e.g. `cs2101`, `CS 2101`) | {bad_codes} |",
        f"| student names in ALL CAPS | {caps} |",
        f"| malformed e-mail addresses | {bad_mail} |",
        f"| exact duplicate rows removed | {stats['duplicates_removed']} |",
        f"| clean rows | {stats['clean_rows']:,} |", "",
        "## Functional-dependency checks on the data", "",
        "For every rule X → Y we count X-values that appear with more than one Y-value.", "",
        "| rule | violating X-values |", "|---|---|",
    ]
    lines += [f"| `{r}` | {n} |" for r, n in fd_summary]
    lines += ["", f"### Repairs by majority vote ({len(log)} cells)", ""]
    rep = pd.DataFrame(log)
    if len(rep):
        rep["kind"] = rep.apply(lambda r: "letter case only" if fold(r.old) == fold(r.new)
                                else "different value", axis=1)
        lines += ["| determined by | column | kind | cells fixed |", "|---|---|---|---|"]
        for (rule, col, kind), g in rep.groupby(["rule", "column", "kind"]):
            lines.append(f"| `{rule}` | `{col}` | {kind} | {len(g)} |")
        lines += ["", "All value changes that were not just letter case:", ""]
        for _, r in rep[rep.kind == "different value"].iterrows():
            lines.append(f"* `{r.key}`: {r.column} `{r.old}` → `{r.new}`")
    lines += ["", "## Result", "",
              "| table | rows |", "|---|---|"]
    lines += [f"| `{k}` | {v:,} |" for k, v in stats["rows_per_table"].items()]
    lines += ["",
              f"* Stored cells: **{stats['cells_flat']:,}** in the flat table vs "
              f"**{stats['cells_normalised']:,}** after normalisation (**{saved:.0%} less**).",
              f"* Joining the tables back (`registration_flat` view) reproduces the cleaned data exactly: "
              f"**{'yes' if stats['lossless'] else 'NO'}**.",
              "* `PRAGMA foreign_key_check`: no violations.", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    s = run()
    print({k: v for k, v in s.items() if k != "rows_per_table"})
    print(s["rows_per_table"])
