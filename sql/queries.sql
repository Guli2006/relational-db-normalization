-- Analytical queries on the normalised database.
-- Each query starts with a "-- name:" header; scripts/run_queries.py runs them
-- all and writes the results to docs/query_results.md.
-- Uses CTEs, window functions, recursive CTEs and relational division.

-- name: q1_semester_order
-- Helper check: chronological order of semesters ("2024-Spring" < "2024-Fall").
-- Plain string ordering would get this wrong ('F' < 'S').
SELECT DISTINCT semester,
       CAST(substr(semester, 1, 4) AS INTEGER) * 2
         + CASE WHEN semester LIKE '%Fall' THEN 1 ELSE 0 END AS term_index
FROM enrollment
ORDER BY term_index;

-- name: q2_student_gpa
-- Credit-weighted GPA on a 4.0 scale. If a course was repeated, only the most
-- recent graded attempt counts (common rule at Turkish universities).
WITH graded AS (
    SELECT e.student_id, e.course_code, e.grade, c.credits, g.points,
           ROW_NUMBER() OVER (
               PARTITION BY e.student_id, e.course_code
               ORDER BY CAST(substr(e.semester, 1, 4) AS INTEGER) * 2
                        + (e.semester LIKE '%Fall') DESC
           ) AS attempt_rank
    FROM enrollment e
    JOIN course c      ON c.course_code = e.course_code
    JOIN grade_scale g ON g.letter = e.grade
)
SELECT s.student_id, s.full_name, s.dept_code,
       SUM(credits)                                   AS credits_attempted,
       ROUND(SUM(points * credits) / SUM(credits), 2) AS gpa
FROM graded
JOIN student s USING (student_id)
WHERE attempt_rank = 1
GROUP BY s.student_id
HAVING SUM(credits) >= 60                      -- at least one year of ECTS credits
ORDER BY gpa DESC, credits_attempted DESC
LIMIT 10;

-- name: q3_top3_per_department
-- Window function: rank students inside their own department.
WITH latest AS (
    SELECT e.*, ROW_NUMBER() OVER (
               PARTITION BY e.student_id, e.course_code
               ORDER BY CAST(substr(e.semester, 1, 4) AS INTEGER) * 2
                        + (e.semester LIKE '%Fall') DESC) AS rk
    FROM enrollment e WHERE e.grade IS NOT NULL
),
gpa AS (
    SELECT l.student_id, SUM(g.points * c.credits) / SUM(c.credits) AS gpa, SUM(c.credits) AS credits
    FROM latest l
    JOIN course c ON c.course_code = l.course_code
    JOIN grade_scale g ON g.letter = l.grade
    WHERE l.rk = 1
    GROUP BY l.student_id
    HAVING SUM(c.credits) >= 60          -- at least one year of ECTS credits
),
ranked AS (
    SELECT d.dept_name, s.full_name, ROUND(gpa.gpa, 2) AS gpa,
           RANK() OVER (PARTITION BY s.dept_code ORDER BY gpa.gpa DESC) AS dept_rank
    FROM gpa
    JOIN student s    ON s.student_id = gpa.student_id
    JOIN department d ON d.dept_code = s.dept_code
)
SELECT * FROM ranked WHERE dept_rank <= 3 ORDER BY dept_name, dept_rank;

-- name: q4_course_difficulty
-- Pass rate and grade distribution per course (completed semesters only).
SELECT c.course_code, c.title,
       COUNT(*)                                                  AS graded,
       ROUND(100.0 * AVG(g.passing), 1)                          AS pass_rate_pct,
       ROUND(AVG(g.points), 2)                                   AS avg_points,
       SUM(e.grade = 'AA')                                       AS n_AA,
       SUM(e.grade IN ('FD', 'FF'))                              AS n_fail
FROM enrollment e
JOIN course c      ON c.course_code = e.course_code
JOIN grade_scale g ON g.letter = e.grade
GROUP BY c.course_code
HAVING COUNT(*) >= 30
ORDER BY pass_rate_pct ASC
LIMIT 8;

-- name: q5_instructor_load
-- Teaching load per instructor in the current semester.
SELECT i.full_name,
       COUNT(DISTINCT sec.course_code || '-' || sec.section_no) AS sections,
       COUNT(e.student_id)                                      AS students,
       GROUP_CONCAT(DISTINCT sec.course_code)                   AS courses
FROM instructor i
JOIN section sec   ON sec.instructor_id = i.instructor_id AND sec.semester = '2025-Fall'
LEFT JOIN enrollment e ON e.course_code = sec.course_code AND e.semester = sec.semester
                      AND e.section_no = sec.section_no
GROUP BY i.instructor_id
ORDER BY students DESC
LIMIT 8;

-- name: q6_prerequisite_chain
-- Recursive CTE: every course that must be completed (directly or
-- indirectly) before Combinatorial Optimization, with its depth.
WITH RECURSIVE chain(course_code, depth) AS (
    SELECT prereq_code, 1 FROM prerequisite WHERE course_code = 'CS4101'
    UNION
    SELECT p.prereq_code, chain.depth + 1
    FROM prerequisite p JOIN chain ON p.course_code = chain.course_code
)
SELECT c.course_code, c.title, MIN(depth) AS min_depth
FROM chain JOIN course c USING (course_code)
GROUP BY c.course_code
ORDER BY min_depth, c.course_code;

-- name: q7_eligible_for_cs4101
-- Relational division: students who have PASSED EVERY direct prerequisite of
-- CS4101 and have not taken CS4101 yet ("there is no prerequisite they lack").
SELECT s.student_id, s.full_name, s.dept_code
FROM student s
WHERE NOT EXISTS (
        SELECT 1 FROM prerequisite p
        WHERE p.course_code = 'CS4101'
          AND NOT EXISTS (
                SELECT 1 FROM enrollment e JOIN grade_scale g ON g.letter = e.grade
                WHERE e.student_id = s.student_id AND e.course_code = p.prereq_code AND g.passing = 1))
  AND NOT EXISTS (SELECT 1 FROM enrollment e
                  WHERE e.student_id = s.student_id AND e.course_code = 'CS4101')
ORDER BY s.student_id
LIMIT 10;

-- name: q8_retake_improvement
-- Students who failed a course and retook it: how much did they improve?
WITH attempts AS (
    SELECT e.student_id, e.course_code, g.points,
           ROW_NUMBER() OVER (PARTITION BY e.student_id, e.course_code
                              ORDER BY CAST(substr(e.semester, 1, 4) AS INTEGER) * 2
                                       + (e.semester LIKE '%Fall')) AS attempt
    FROM enrollment e JOIN grade_scale g ON g.letter = e.grade
)
SELECT a1.course_code,
       COUNT(*)                              AS retakes,
       ROUND(AVG(a1.points), 2)              AS first_attempt_avg,
       ROUND(AVG(a2.points), 2)              AS second_attempt_avg,
       ROUND(100.0 * AVG(a2.points >= 1.0), 1) AS passed_on_retake_pct
FROM attempts a1
JOIN attempts a2 ON a2.student_id = a1.student_id AND a2.course_code = a1.course_code
                AND a2.attempt = 2
WHERE a1.attempt = 1 AND a1.points < 1.0
GROUP BY a1.course_code
HAVING COUNT(*) >= 3
ORDER BY retakes DESC;
