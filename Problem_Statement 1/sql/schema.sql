-- ============================================================================
-- Relational SQLite Schema for Intern Data Pipeline Project
-- Covers:
--   1. Books & Authors (Many-to-Many) from Open Library REST API
--   2. Students & Test Scores (One-to-Many) from Students JSON API
--   3. Users imported from CSV with validation & deduplication
--   4. Ingestion Audit Logs, Triggers, Indexes, and Analytical Views
-- ============================================================================

PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

-- ----------------------------------------------------------------------------
-- 1. Books & Authors (Task 1)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS books (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    work_key            TEXT    NOT NULL UNIQUE,
    title               TEXT    NOT NULL CHECK (length(trim(title)) > 0),
    publication_year    INTEGER CHECK (publication_year IS NULL OR (publication_year BETWEEN 1000 AND 2100)),
    edition_count       INTEGER NOT NULL DEFAULT 1 CHECK (edition_count >= 0),
    primary_subject     TEXT,
    created_at          TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at          TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS authors (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    author_key          TEXT    UNIQUE,
    name                TEXT    NOT NULL UNIQUE CHECK (length(trim(name)) > 0)
);

CREATE TABLE IF NOT EXISTS book_authors (
    book_id             INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
    author_id           INTEGER NOT NULL REFERENCES authors(id) ON DELETE CASCADE,
    author_order        INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (book_id, author_id)
);

CREATE INDEX IF NOT EXISTS idx_books_year ON books(publication_year);
CREATE INDEX IF NOT EXISTS idx_books_title ON books(title);
CREATE INDEX IF NOT EXISTS idx_authors_name ON authors(name);

CREATE TRIGGER IF NOT EXISTS trg_books_updated_at
AFTER UPDATE ON books
FOR EACH ROW
WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE books SET updated_at = datetime('now') WHERE id = NEW.id;
END;

-- ----------------------------------------------------------------------------
-- 2. Students & Test Scores (Task 2)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS students (
    id                  INTEGER PRIMARY KEY,
    name                TEXT    NOT NULL CHECK (length(trim(name)) > 0),
    age                 INTEGER CHECK (age IS NULL OR (age BETWEEN 5 AND 120)),
    active              INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    favorite_color      TEXT,
    created_at          TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at          TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS student_scores (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    student_id          INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    assessment_index    INTEGER NOT NULL CHECK (assessment_index >= 1),
    score               REAL    NOT NULL CHECK (score >= 0.0 AND score <= 100.0),
    UNIQUE (student_id, assessment_index)
);

CREATE INDEX IF NOT EXISTS idx_student_scores_student ON student_scores(student_id);

CREATE TRIGGER IF NOT EXISTS trg_students_updated_at
AFTER UPDATE ON students
FOR EACH ROW
WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE students SET updated_at = datetime('now') WHERE id = NEW.id;
END;

-- ----------------------------------------------------------------------------
-- 3. Users CSV Import (Task 3)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    external_id         INTEGER UNIQUE,
    name                TEXT    NOT NULL CHECK (length(trim(name)) > 0),
    username            TEXT,
    email               TEXT    NOT NULL UNIQUE CHECK (instr(email, '@') > 1),
    phone               TEXT,
    website             TEXT,
    city                TEXT,
    company             TEXT,
    created_at          TEXT    NOT NULL DEFAULT (datetime('now')),
    updated_at          TEXT    NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
CREATE INDEX IF NOT EXISTS idx_users_city ON users(city);

CREATE TRIGGER IF NOT EXISTS trg_users_updated_at
AFTER UPDATE ON users
FOR EACH ROW
WHEN NEW.updated_at = OLD.updated_at
BEGIN
    UPDATE users SET updated_at = datetime('now') WHERE id = NEW.id;
END;

-- ----------------------------------------------------------------------------
-- 4. Ingestion Audit Log
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ingestion_logs (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    pipeline_name       TEXT    NOT NULL,
    source              TEXT    NOT NULL,
    records_processed   INTEGER NOT NULL DEFAULT 0,
    records_inserted    INTEGER NOT NULL DEFAULT 0,
    records_updated     INTEGER NOT NULL DEFAULT 0,
    records_skipped     INTEGER NOT NULL DEFAULT 0,
    status              TEXT    NOT NULL CHECK (status IN ('success', 'fallback', 'error')),
    notes               TEXT,
    executed_at         TEXT    NOT NULL DEFAULT (datetime('now'))
);

-- ----------------------------------------------------------------------------
-- 5. Analytical Views (Using GROUP BY, GROUP_CONCAT, Window Functions)
-- ----------------------------------------------------------------------------
CREATE VIEW IF NOT EXISTS v_books_summary AS
SELECT
    b.id,
    b.work_key,
    b.title,
    COALESCE(GROUP_CONCAT(a.name, ', '), 'Unknown Author') AS authors,
    b.publication_year,
    b.edition_count,
    b.primary_subject
FROM books b
LEFT JOIN book_authors ba ON ba.book_id = b.id
LEFT JOIN authors a ON a.id = ba.author_id
GROUP BY b.id, b.work_key, b.title, b.publication_year, b.edition_count, b.primary_subject;

CREATE VIEW IF NOT EXISTS v_student_averages AS
WITH per_student AS (
    SELECT
        s.id AS student_id,
        s.name,
        s.age,
        s.active,
        COUNT(sc.id) AS test_count,
        ROUND(AVG(sc.score), 3) AS average_score,
        MIN(sc.score) AS min_score,
        MAX(sc.score) AS max_score
    FROM students s
    LEFT JOIN student_scores sc ON sc.student_id = s.id
    GROUP BY s.id, s.name, s.age, s.active
)
SELECT
    student_id,
    name,
    age,
    active,
    test_count,
    average_score,
    min_score,
    max_score,
    ROUND(AVG(average_score) OVER (), 3) AS cohort_average,
    RANK() OVER (ORDER BY average_score DESC) AS performance_rank
FROM per_student;
