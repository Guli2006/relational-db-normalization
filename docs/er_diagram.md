# Entity–relationship diagram

```mermaid
erDiagram
    DEPARTMENT ||--o{ STUDENT : "enrols"
    DEPARTMENT ||--o{ COURSE : "offers"
    INSTRUCTOR ||--o{ STUDENT : "advises"
    INSTRUCTOR ||--o{ SECTION : "teaches"
    COURSE ||--o{ SECTION : "is offered as"
    COURSE ||--o{ PREREQUISITE : "requires"
    COURSE ||--o{ PREREQUISITE : "is required by"
    SECTION ||--o{ ENROLLMENT : "contains"
    STUDENT ||--o{ ENROLLMENT : "takes"
    GRADE_SCALE |o--o{ ENROLLMENT : "grades"

    DEPARTMENT {
        text dept_code PK
        text dept_name UK
        text faculty
    }
    INSTRUCTOR {
        text instructor_id PK
        text full_name
    }
    STUDENT {
        text student_id PK
        text full_name
        text email UK
        text dept_code FK
        text advisor_id FK
    }
    COURSE {
        text course_code PK
        text title
        int credits
        text dept_code FK
    }
    PREREQUISITE {
        text course_code PK, FK
        text prereq_code PK, FK
    }
    SECTION {
        text course_code PK, FK
        text semester PK
        int section_no PK
        text instructor_id FK
        text room
    }
    ENROLLMENT {
        text student_id PK, FK
        text course_code PK, FK
        text semester PK, FK
        int section_no FK
        text grade FK
    }
    GRADE_SCALE {
        text letter PK
        real points
        int passing
    }
```

* `ENROLLMENT → SECTION` is a composite foreign key `(course_code, semester, section_no)`.
* `PREREQUISITE` is a many-to-many self-relationship on `COURSE`.
* `ENROLLMENT.grade` is `NULL` while the semester is in progress.
