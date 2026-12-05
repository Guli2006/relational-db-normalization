-- Normalised university registration schema (BCNF).
-- Derived from the decomposition in docs/normalization_report.md.
-- Target: SQLite 3.35+ (also valid PostgreSQL apart from PRAGMA).

PRAGMA foreign_keys = ON;

DROP TABLE IF EXISTS enrollment;
DROP TABLE IF EXISTS section;
DROP TABLE IF EXISTS prerequisite;
DROP TABLE IF EXISTS course;
DROP TABLE IF EXISTS student;
DROP TABLE IF EXISTS instructor;
DROP TABLE IF EXISTS department;
DROP TABLE IF EXISTS grade_scale;

-- dept_code -> dept_name, faculty ;  dept_name -> dept_code
CREATE TABLE department (
    dept_code   TEXT PRIMARY KEY,
    dept_name   TEXT NOT NULL UNIQUE,
    faculty     TEXT NOT NULL
);

-- instructor_id -> instructor_name   (advisors are instructors too)
CREATE TABLE instructor (
    instructor_id TEXT PRIMARY KEY,
    full_name     TEXT NOT NULL
);

-- student_id -> name, email, dept_code, advisor_id ;  email -> student_id
CREATE TABLE student (
    student_id  TEXT PRIMARY KEY,
    full_name   TEXT NOT NULL,
    email       TEXT NOT NULL UNIQUE CHECK (email LIKE '%_@_%.__%' AND email NOT LIKE '%@%@%'),
    dept_code   TEXT NOT NULL REFERENCES department(dept_code),
    advisor_id  TEXT REFERENCES instructor(instructor_id) ON DELETE SET NULL
);

-- course_code -> title, credits, dept_code
CREATE TABLE course (
    course_code TEXT PRIMARY KEY CHECK (course_code = UPPER(course_code) AND course_code NOT LIKE '% %'),
    title       TEXT NOT NULL,
    credits     INTEGER NOT NULL CHECK (credits BETWEEN 1 AND 15),
    dept_code   TEXT NOT NULL REFERENCES department(dept_code)
);

-- Many-to-many self-relationship on course.
CREATE TABLE prerequisite (
    course_code TEXT NOT NULL REFERENCES course(course_code) ON DELETE CASCADE,
    prereq_code TEXT NOT NULL REFERENCES course(course_code) ON DELETE CASCADE,
    PRIMARY KEY (course_code, prereq_code),
    CHECK (course_code <> prereq_code)
);

-- (course_code, semester, section_no) -> instructor_id, room
CREATE TABLE section (
    course_code   TEXT NOT NULL REFERENCES course(course_code),
    semester      TEXT NOT NULL CHECK (semester GLOB '[0-9][0-9][0-9][0-9]-*'),
    section_no    INTEGER NOT NULL CHECK (section_no >= 1),
    instructor_id TEXT REFERENCES instructor(instructor_id),
    room          TEXT,
    PRIMARY KEY (course_code, semester, section_no)
);

-- Letter grades of the Turkish university system and their grade points.
CREATE TABLE grade_scale (
    letter  TEXT PRIMARY KEY,
    points  REAL NOT NULL CHECK (points BETWEEN 0 AND 4),
    passing INTEGER NOT NULL CHECK (passing IN (0, 1))
);

-- (student_id, course_code, semester) -> section_no, grade
CREATE TABLE enrollment (
    student_id  TEXT NOT NULL REFERENCES student(student_id) ON DELETE CASCADE,
    course_code TEXT NOT NULL,
    semester    TEXT NOT NULL,
    section_no  INTEGER NOT NULL,
    grade       TEXT REFERENCES grade_scale(letter),   -- NULL = still in progress
    PRIMARY KEY (student_id, course_code, semester),
    FOREIGN KEY (course_code, semester, section_no)
        REFERENCES section(course_code, semester, section_no)
);

-- Indexes for the foreign keys that are not a prefix of a primary key.
CREATE INDEX idx_student_dept       ON student(dept_code);
CREATE INDEX idx_student_advisor    ON student(advisor_id);
CREATE INDEX idx_section_instructor ON section(instructor_id);
CREATE INDEX idx_enrollment_section ON enrollment(course_code, semester, section_no);

INSERT INTO grade_scale(letter, points, passing) VALUES
    ('AA', 4.0, 1), ('BA', 3.5, 1), ('BB', 3.0, 1), ('CB', 2.5, 1), ('CC', 2.0, 1),
    ('DC', 1.5, 1), ('DD', 1.0, 1), ('FD', 0.5, 0), ('FF', 0.0, 0);

-- Convenience view: reconstructs the original flat export with joins
-- (the decomposition is lossless, so nothing is lost).
DROP VIEW IF EXISTS registration_flat;
CREATE VIEW registration_flat AS
SELECT s.student_id, s.full_name AS student_name, s.email AS student_email,
       d.dept_code, d.dept_name, d.faculty,
       s.advisor_id, adv.full_name AS advisor_name,
       c.course_code, c.title AS course_title, c.credits, c.dept_code AS course_dept,
       e.semester, e.section_no AS section,
       sec.instructor_id, ins.full_name AS instructor_name, sec.room, e.grade
FROM enrollment e
JOIN student s       ON s.student_id = e.student_id
JOIN department d    ON d.dept_code = s.dept_code
LEFT JOIN instructor adv ON adv.instructor_id = s.advisor_id
JOIN course c        ON c.course_code = e.course_code
JOIN section sec     ON sec.course_code = e.course_code AND sec.semester = e.semester
                    AND sec.section_no = e.section_no
LEFT JOIN instructor ins ON ins.instructor_id = sec.instructor_id;
