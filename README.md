# Relational Database Design & Normalization

![CI](https://github.com/Guli2006/relational-db-normalization/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/Python-3.10%2B-blue) ![SQL](https://img.shields.io/badge/SQL-SQLite-lightgrey) ![Tests](https://img.shields.io/badge/tests-320%20passing-brightgreen) ![License: MIT](https://img.shields.io/badge/license-MIT-green)

The project starts from a messy, flat 18-column spreadsheet export of university
course registrations and turns it into a clean **BCNF** relational database.
The normalization is computed **algorithmically from functional dependencies**
rather than by hand, and the decomposition is verified to be lossless and
dependency-preserving. The data is then cleaned in Python, loaded into SQLite
with integrity constraints, and analysed with SQL.

*Started as coursework for Database Management Systems (Dokuz Eylül University).*

```
raw CSV (6 229 rows × 18 cols, messy)
   │  scripts/preprocess.py   clean → dedupe → check FDs on data → repair
   ▼
normalised SQLite DB (7 tables + grade scale)   ◄── sql/schema.sql (from the BCNF decomposition)
   │  scripts/run_queries.py
   ▼
analysis (window functions, recursive CTEs, relational division)
```

## 1. Normalisation theory, implemented — `normalization/fd.py`

A small library that implements the textbook algorithms:

| function | what it does |
|---|---|
| `closure(X, F)` | attribute closure X⁺ |
| `minimal_cover(F)` | canonical cover (singleton RHS, no extraneous attributes, no redundant FDs) |
| `candidate_keys(R, F)` | **all** candidate keys, with pruning (attributes never on a RHS are in every key) |
| `normal_form(R, F)` | 1NF / 2NF / 3NF / BCNF, plus the violating dependency |
| `bcnf_decompose(R, F)` | lossless BCNF decomposition, with a step-by-step trace |
| `synthesize_3nf(R, F)` | Bernstein's 3NF synthesis (lossless + dependency preserving) |
| `is_lossless(R, D, F)` | the **chase** (tableau) test |
| `preserves_dependencies(F, D)` | dependency preservation test |

It is tested on textbook examples (e.g. the *Street–City–Zip* relation that is
in 3NF but whose BCNF decomposition necessarily loses a dependency) and on
**300 random schemas**, checking that every result is lossless, in the claimed
normal form, and that the minimal cover is equivalent to F.

## 2. Applying it to the registration data

The business rules of the export, written as functional dependencies:

```
student_id                       → student_name, student_email, dept_code, advisor_id
student_email                    → student_id
dept_code                        → dept_name, faculty           dept_name → dept_code
advisor_id → advisor_name        instructor_id → instructor_name
course_code                      → course_title, credits, course_dept
course_code, semester, section   → instructor_id, room
student_id, course_code, semester → section, grade
```

`python -m normalization.analyze_university` computes everything else
([full report](docs/normalization_report.md)):

* **Candidate keys:** `{student_id, course_code, semester}` and `{student_email, course_code, semester}`
* **Current normal form: 1NF.** For example, `course_code → course_title` is a partial dependency on part of the key.
* **BCNF decomposition (6 splits) → 7 relations**. The chase test confirms it is **lossless**, and it is **dependency preserving**.
  Bernstein's 3NF synthesis gives the same 7 relations, all of them in BCNF.

The resulting schema ([`sql/schema.sql`](sql/schema.sql), [ER diagram](docs/er_diagram.md)):

```mermaid
erDiagram
    DEPARTMENT ||--o{ STUDENT : enrols
    DEPARTMENT ||--o{ COURSE : offers
    INSTRUCTOR ||--o{ STUDENT : advises
    INSTRUCTOR ||--o{ SECTION : teaches
    COURSE ||--o{ SECTION : "offered as"
    COURSE ||--o{ PREREQUISITE : requires
    SECTION ||--o{ ENROLLMENT : contains
    STUDENT ||--o{ ENROLLMENT : takes
    GRADE_SCALE |o--o{ ENROLLMENT : grades
```

The schema includes primary keys, a composite foreign key from `enrollment` to `section`,
`UNIQUE` on alternate keys (`email`, `dept_name`), `CHECK` constraints (e-mail
format, canonical course codes, credit range, valid letter grades) and indexes on
foreign keys. A `registration_flat` view joins everything back into the original shape.

## 3. Cleaning and loading — `scripts/preprocess.py`

The generator (`scripts/generate_data.py`) creates a realistic export with
problems like the ones found in real data ([full report](docs/data_quality_report.md)):

| problem in raw data | count | fix |
|---|---|---|
| leading/trailing whitespace | 474 cells | trim |
| course codes like `cs2101`, `CS 2101` | 472 rows | canonical `CS2101` |
| student names in ALL CAPS | 168 rows | majority spelling via `student_id → student_name` |
| exact duplicate rows | 40 | removed |
| e-mail typos (`name@@…`) | 6 rows | majority vote via `student_id → student_email` |
| stale course title (`Database Systems`) | 4 rows | majority vote via `course_code → course_title` |

The key idea is that **the functional dependencies are also data-quality
rules**. For every `X → Y`, the pipeline finds X-values that appear with
several Y-values, repairs them by majority vote, and logs every change.
ALL-CAPS names are fixed this way rather than with `str.lower()`, because of
Turkish dotted/dotless *i*: `YILMAZ → Yılmaz` but `ISMOILOV → Ismoilov`.

**Result:** 111 402 stored cells → 33 484 (**70 % less**), zero foreign-key
violations, and the join view reproduces the cleaned data **exactly**, which is an
empirical confirmation that the decomposition is lossless.

## 4. Analysis — `sql/queries.sql`

[All queries and results](docs/query_results.md). Highlights:

| query | technique |
|---|---|
| Credit-weighted GPA, counting only the **latest attempt** of a repeated course | `ROW_NUMBER() OVER (PARTITION BY …)` |
| Top 3 students per department | `RANK() OVER (PARTITION BY dept)` |
| Full prerequisite chain of *Combinatorial Optimization* | `WITH RECURSIVE` |
| Students eligible for a course (passed **all** prerequisites) | relational division with double `NOT EXISTS` |
| Hardest courses, retake improvement, instructor load | aggregation, `HAVING`, self-join |

One detail: semesters such as `2024-Spring` and `2024-Fall` cannot be ordered as
strings (`'F' < 'S'` would put Fall first), so queries order by `year·2 + (term = Fall)`.

## Tests

`pytest -q` runs **320 tests**:
* FD algorithms on textbook cases and 300 random schemas;
* end-to-end pipeline: losslessness, FK/integrity checks, repaired values;
* the constraints **reject** bad data (malformed e-mail, unknown department, invalid grade, missing section, self-prerequisite);
* the update, insertion and deletion **anomalies are gone** (renaming a course touches exactly one row, and so on);
* the SQL GPA query matches an independent pandas computation.

## Run it

```bash
pip install -r requirements.txt
python scripts/generate_data.py           # optional: regenerate the raw data
python -m normalization.analyze_university
python scripts/preprocess.py              # -> data/university.db
python scripts/run_queries.py
pytest -q
```

All names in the dataset are fictional and randomly generated.

## License

MIT © 2026 Guli Jumaniyazova
