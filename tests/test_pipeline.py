"""End-to-end tests: cleaning, loading, constraints, anomalies and queries."""
import sqlite3
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import preprocess  # noqa: E402
import run_queries  # noqa: E402


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    path = tmp_path_factory.mktemp("db") / "test.db"
    stats = preprocess.run(db_path=path, report_path=None)
    con = sqlite3.connect(path)
    con.execute("PRAGMA foreign_keys = ON")
    yield path, con, stats
    con.close()


def test_pipeline_stats(db):
    _, _, stats = db
    assert stats["duplicates_removed"] == 40
    assert stats["lossless"]
    assert stats["cells_normalised"] < 0.4 * stats["cells_flat"]


def test_data_satisfies_constraints(db):
    _, con, _ = db
    assert con.execute("PRAGMA foreign_key_check").fetchall() == []
    assert con.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    # every course code is canonical and every e-mail has exactly one @
    assert con.execute("SELECT COUNT(*) FROM course WHERE course_code <> UPPER(REPLACE(course_code,' ',''))"
                       ).fetchone()[0] == 0
    assert con.execute("SELECT COUNT(*) FROM student WHERE email LIKE '%@%@%'").fetchone()[0] == 0
    # the stale catalogue title was repaired
    assert con.execute("SELECT title FROM course WHERE course_code='CS2201'").fetchone()[0] == \
        "Database Management Systems"


@pytest.mark.parametrize("sql", [
    # malformed e-mail
    "INSERT INTO student VALUES ('X1', 'Test', 'a@@b.com', 'CS', NULL)",
    # unknown department (foreign key)
    "INSERT INTO student VALUES ('X2', 'Test', 'x2@b.com', 'BIO', NULL)",
    # non-canonical course code
    "INSERT INTO course VALUES ('cs 9999', 'X', 5, 'CS')",
    # invalid letter grade
    "UPDATE enrollment SET grade = 'A+' WHERE rowid = 1",
    # enrolment in a section that does not exist
    "UPDATE enrollment SET section_no = 99 WHERE rowid = 1",
    # a course cannot be its own prerequisite
    "INSERT INTO prerequisite VALUES ('CS1101', 'CS1101')",
])
def test_constraints_reject_bad_data(db, sql):
    _, con, _ = db
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(sql)
    con.rollback()


def test_anomalies_are_gone(db):
    _, con, _ = db
    # Update anomaly: renaming a course touches exactly ONE row.
    cur = con.execute("UPDATE course SET title = 'Algorithms' WHERE course_code = 'CS3101'")
    assert cur.rowcount == 1
    # Insertion anomaly: a course nobody has taken yet can be stored.
    con.execute("INSERT INTO course VALUES ('CS4999', 'Research Project', 10, 'CS')")
    # Deletion anomaly: removing all of a student's enrolments keeps the student.
    sid = con.execute("SELECT student_id FROM student LIMIT 1").fetchone()[0]
    con.execute("DELETE FROM enrollment WHERE student_id = ?", (sid,))
    assert con.execute("SELECT COUNT(*) FROM student WHERE student_id = ?", (sid,)).fetchone()[0] == 1
    con.rollback()


def test_gpa_query_matches_pandas(db):
    path, con, _ = db
    res = run_queries.run(path)["q2_student_gpa"]
    e = pd.read_sql("""SELECT e.student_id, e.course_code, e.semester, c.credits, g.points
                       FROM enrollment e JOIN course c USING(course_code)
                       JOIN grade_scale g ON g.letter = e.grade""", con)
    e["t"] = e.semester.str[:4].astype(int) * 2 + e.semester.str.endswith("Fall")
    latest = e.sort_values("t").groupby(["student_id", "course_code"]).tail(1)
    for _, row in res.iterrows():
        s = latest[latest.student_id == row.student_id]
        expected = (s.points * s.credits).sum() / s.credits.sum()
        assert row.gpa == pytest.approx(round(expected, 2))


def test_recursive_prerequisites(db):
    path, _, _ = db
    chain = run_queries.run(path)["q6_prerequisite_chain"]
    assert set(chain.course_code) == {"CS3101", "MATH2201", "CS2101", "CS2102", "CS1102", "CS1101"}


def test_all_queries_run(db):
    path, _, _ = db
    results = run_queries.run(path)
    assert len(results) == 8
    assert all(len(df) > 0 for df in results.values())
